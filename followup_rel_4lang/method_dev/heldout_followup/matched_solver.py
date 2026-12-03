"""Run all paired study arms with one solver environment and an exact-batch journal."""
import argparse
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from . import archive as a
from .statistics import stats


def load_group(group):
    with a.local_rows(Path(group['bundle'])) as file:
        base = a.index(json.load(file)['rows'], lambda r: r['pair_id'])
    with a.local_rows(Path(group['controls'])) as file:
        controls = a.index(a.json_lines(file), lambda r: r['pair_id'])
    if base.keys() != controls.keys():
        raise ValueError('Control pair coverage differs from editor input')
    identities = {key: r['parallel_id'] for key, r in sorted(base.items())}
    texts = {condition: {key: c[condition] for key, c in controls.items()} for condition in ('O', 'T')}
    for prefix, folder in group['editors'].items():
        folder = Path(folder)
        if not (folder / 'complete.json').is_file():
            raise ValueError(f'Incomplete edit run at {folder}')
        with a.local_rows(folder / 'edits.jsonl.gz') as file:
            edits = a.index(a.json_lines(file), lambda r: (r['pair_id'], r['scope']))
        if set(edits) != {(key, scope) for key in base for scope in ('S', 'H')}:
            raise ValueError(f'Edit coverage differs at {folder}')
        for scope in ('S', 'H'):
            ordered = {}
            for key, original in base.items():
                edit = edits[key, scope]
                if any(edit[k] != original[k] for k in ('image_path', 'image_sha256', 'parallel_id')):
                    raise ValueError(f'Edit changed row identity at {key}')
                ordered[key] = edit['question_stem'] + ' ' + ' '.join(f'{k}: {edit["options"][k]}' for k in 'ABCD')
            texts[prefix + '_' + scope] = ordered
    return base, controls, identities, texts


def run(args):
    from mpr_crosslocale.inference.run_rel_followup import code_identity, predict_chunk
    from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
    from mpr_crosslocale.inference.system_prompts import build_system_prompt

    groups = json.loads(args.groups.read_text(encoding='utf-8'))
    frozen = a.git_json(a.held_path(args.solver, 'L') + '/run_contract.json')
    config = frozen['model_config']
    if not args.mock:
        expected = {k: sha for k, sha in frozen['code_sha256'].items() if k != 'run_method6.py'}
        if code_identity() != expected:
            raise ValueError('Current solver source differs from archived configuration')
        prompt, _, template = build_system_prompt('english_fixed', 'en')
        if (prompt, template) != (frozen['system_prompt'], frozen['prompt_template_version']):
            raise ValueError('Solver prompt differs from archived configuration')
    hw = hardware_metadata() if not args.mock else None
    contract = {'archive': a.ARCHIVE, 'mode': 'mock' if args.mock else 'new-matched-cuda',
                'config': config, 'batch_size': frozen['batch_size'], 'software': software_versions(),
                'hardware': hw, 'code': code_identity(), 'seed': 42, 'groups': groups}
    dest = args.out
    dest.mkdir(parents=True, exist_ok=True)
    lock = dest / 'contract.json'
    if lock.exists() and json.loads(lock.read_text(encoding='utf-8')) != contract:
        raise ValueError('Solver environment or plan changed. Use a new output directory.')
    a.write_json(lock, contract)
    runtime_config = config.copy()
    if not args.mock:
        if args.snapshot.name != config['revision'] or not (args.snapshot / 'config.json').is_file():
            raise ValueError('An existing pinned solver snapshot is required')
        runtime_config.update(model_id=str(args.snapshot.resolve()), revision=None)
    options = SimpleNamespace(mock_model=args.mock, no_score_labels=False, seed=42,
                              data_root=args.data_root, strict_batch_size=True)
    adapter = None
    count = frozen['batch_size']
    with sqlite3.connect(dest / 'predictions.sqlite') as db:
        db.execute('CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, predictions TEXT NOT NULL)')
        for group in groups:
            base, controls, items, texts = load_group(group)
            columns = list(texts)
            scores = {key: [] for key in items}
            totals = {cond: {'parsed': 0, 'rows': 0, 'reused_rows': 0} for cond in columns}
            keys = list(items)
            for condition, questions in texts.items():
                print(group['name'], condition, len(keys), flush=True)
                for start in range(0, len(keys), count):
                    pair_ids = keys[start:start + count]
                    batch_key = a.text_hash(json.dumps([(k, base[k]['image_sha256'], questions[k], controls[k]['gold_answer'])
                                                        for k in pair_ids], ensure_ascii=False))
                    cached = db.execute('SELECT predictions FROM batches WHERE id=?', (batch_key,)).fetchone()
                    if cached:
                        predictions = json.loads(cached[0])
                        totals[condition]['reused_rows'] += len(predictions)
                    else:
                        if adapter is None and not args.mock:
                            import torch
                            from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
                            from transformers import set_seed

                            torch.set_num_threads(3)
                            set_seed(42)
                            if torch.cuda.mem_get_info()[0] < 24 * 2**30:
                                raise RuntimeError('Fewer than 24 GiB free for the solver')
                            adapter = _build_model_adapter(SimpleNamespace(attn_implementation=None, device_map='cuda:0'),
                                                           runtime_config)
                        chunk = [(key, {'pair_id': key, 'condition': 'paired', 'image_path': base[key]['image_path'],
                                        'question': questions[key], 'gold_answer': controls[key]['gold_answer']})
                                 for key in pair_ids]
                        result = list(predict_chunk(adapter, chunk, options, runtime_config, frozen['system_prompt']))
                        if [key for key, _, _ in result] != pair_ids or any(r['status'] != 'success' for _, _, r in result):
                            detail = next((r.get('error_message', '') for _, _, r in result if r['status'] != 'success'), '')
                            raise RuntimeError(f'Batch failed at {group["name"]}/{condition}/{start}: {detail}')
                        predictions = [{'key': key, 'label': r.get('parsed_generated_label') if r['parse_success'] else None}
                                       for key, _, r in result]
                        with db:
                            db.execute('INSERT INTO batches VALUES (?,?)', (batch_key, json.dumps(predictions)))
                    if [p['key'] for p in predictions] != pair_ids:
                        raise ValueError('Prediction journal batch does not match queue order')
                    for p in predictions:
                        key = p['key']
                        totals[condition]['rows'] += 1
                        totals[condition]['parsed'] += p['label'] is not None
                        scores[key].append(int(p['label'] == controls[key]['gold_answer']))
            contrasts = {f'{left}_minus_{right}': (columns.index(left), columns.index(right))
                         for left, right in group['comparisons']}
            result = stats(items, scores, contrasts)
            a.write_json(dest / (group['name'] + '.json'), {'columns': columns, 'counts': totals,
                                                           'statistics': result, 'mode': contract['mode']})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--groups', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--solver', required=True)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--data-root', type=Path, required=True)
    p.add_argument('--mock', action='store_true')
    run(p.parse_args())
