"""P1 downstream. Replay affected batches in the original queue order."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

from . import archive as a


def held_or_main_path(model, split):
    if split == 'heldout':
        return a.held_path(model, 'L')
    return f'{a.FIXED}/results/unpacked/{model}/followup_rel_6lang/results/method6L_{model}/full'


def archived_batches(path, originals):
    with a.rows_from_git(path + '/predictions.jsonl.gz') as rows:
        records = list(rows)
    seen, batches = set(), {}
    for row in records:
        key = row['pair_id'], row['condition']
        if key in seen or key[0] not in originals or row['status'] != 'success':
            raise ValueError(f'Invalid baseline prediction {key}')
        seen.add(key)
        batches.setdefault(row['batch_id'], []).append(row)
    if seen != {(key, c) for key in originals for c in ('M_S', 'M_H')}:
        raise ValueError('Incomplete baseline queue')
    for batch_id, batch in batches.items():
        ids = json.dumps([x['input_id'] for x in batch], sort_keys=True, ensure_ascii=False)
        if (any(x['batch_size'] != len(batch) for x in batch) or
                hashlib.sha256(ids.encode()).hexdigest() != batch_id):
            raise ValueError(f'Incomplete or reordered archived batch {batch_id}')
    return batches


def candidate_questions(path, originals):
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        rows = a.index(a.json_lines(stream), lambda r: (r['pair_id'], r['scope']))
    if set(rows) != {(key, scope) for key, _ in rows for scope in ('S', 'H')}:
        raise ValueError('Each candidate pair must have both S and H')
    changed = {}
    for (key, scope), row in rows.items():
        source = originals[key]
        for name in ('image_sha256', 'image_path', 'source_language', 'gui_language', 'parallel_id', 'option_order'):
            if row[name] != source[name]:
                raise ValueError(f'Candidate differs from frozen input identity at {key}: {name}')
        if list(row['options']) != list('ABCD'):
            raise ValueError(f'Invalid candidate options at {key}')
        changed[key, 'M_' + scope] = row['question_stem'] + ' ' + ' '.join(f'{c}: {row["options"][c]}' for c in 'ABCD')
    return changed


def verify_images(data_root, originals, batches):
    images = {}
    for batch in batches.values():
        for row in batch:
            source = originals[row['pair_id']]
            images[source['image_path']] = source['image_sha256']
    for path, sha in images.items():
        target = (data_root / path).resolve()
        if not target.is_relative_to(data_root):
            raise ValueError(f'Image resolves outside the data root: {path}')
        with target.open('rb') as stream:
            if a.sha256_stream(stream) != sha:
                raise ValueError(f'Image hash mismatch at {path}')


def official_ot(model, originals):
    path = a.held_path(model, 'OT')
    contract = a.git_json(path + '/run_contract.json')
    with a.rows_from_git(path + '/predictions.jsonl.gz') as rows:
        values = a.index(rows, lambda r: (r['pair_id'], r['condition']))
    if values.keys() != {(key, c) for key in originals for c in ('M_S', 'M_H')}:
        raise ValueError('Official O/T rows have different pair coverage')
    for row in values.values():
        if row['experiment_fingerprint'] != contract['experiment_fingerprint'] or row['status'] != 'success':
            raise ValueError('Official O/T rows do not belong to the completed baseline')
    return values


def solve(dest, originals, batches, affected, changed, setup, run):
    out = a.output_dir(dest) if not dest.exists() else dest
    locked = out / 'contract.json'
    if locked.exists():
        if json.loads(locked.read_text(encoding='utf-8')) != setup:
            raise ValueError('Delta run contract differs. Use a separate output directory.')
    elif any(out.iterdir()):
        raise ValueError('Delta output already exists without a run contract')
    else:
        a.write_json(locked, setup)
    with sqlite3.connect(out / 'predictions.sqlite') as db:
        db.execute('CREATE TABLE IF NOT EXISTS batches (batch_id TEXT PRIMARY KEY, predictions TEXT NOT NULL)')
        done = {key for key, in db.execute('SELECT batch_id FROM batches')}
        if not done <= affected.keys():
            raise ValueError('Unexpected batch in prediction journal')
        pending = {key: batch for key, batch in affected.items() if key not in done}
        if pending:
            predict = run()
            for count, (batch_id, batch) in enumerate(pending.items(), len(done) + 1):
                chunk = []
                for old in batch:
                    pair = old['pair_id']
                    row = {k: old[k] for k in ('pair_id', 'parallel_id', 'gold_answer', 'condition', 'question')}
                    row['image_path'] = originals[pair]['image_path']
                    row['question'] = changed.get((pair, row['condition']), row['question'])
                    chunk.append((old['input_id'], row))
                results = [(key, r) for key, _, r in predict(chunk)]
                if [key for key, _ in results] != [key for key, _ in chunk]:
                    raise ValueError(f'Delta inference changed order at {batch_id}')
                if any(r['status'] != 'success' or r['batch_id'] != batch_id for _, r in results):
                    raise RuntimeError(f'Batch {batch_id} failed or split. Stored batches are safe to resume.')
                if not setup['mock']:
                    for old, (_, new) in zip(batch, results):
                        if ((old['pair_id'], old['condition']) not in changed and
                                old['rendered_prompt'] != new['rendered_prompt']):
                            raise ValueError(f'Unchanged row rendered differently in {batch_id}')
                scored = [{'input_id': key, 'parsed_generated_label': r['parsed_generated_label'],
                           'parse_success': r['parse_success'], 'runtime_ms': r['inference_runtime_ms']}
                          for key, r in results]
                with db:
                    db.execute('INSERT INTO batches VALUES (?, ?)', (batch_id, json.dumps(scored)))
                if count % 100 == 0 or count == len(affected):
                    print(f'Scored {count}/{len(affected)} batches', flush=True)
        repaired = {}
        for batch_id, payload in db.execute('SELECT batch_id, predictions FROM batches'):
            rows = json.loads(payload)
            if [r['input_id'] for r in rows] != [r['input_id'] for r in batches[batch_id]]:
                raise ValueError(f'Prediction journal is inconsistent at {batch_id}')
            repaired.update({r['input_id']: r for r in rows})
    counts = Counter()
    scores = {}
    for batch in batches.values():
        for old in batch:
            pair = old['pair_id']
            use_new = not setup['reuse_archive'] or (pair, old['condition']) in changed
            new = repaired.get(old['input_id'], old) if use_new else old
            correct = bool(new['parse_success'] and new['parsed_generated_label'] == old['gold_answer'])
            counts[old['condition'] + '_old_correct'] += bool(old['correct'])
            counts[old['condition'] + '_new_correct'] += correct
            counts[old['condition'] + '_unparsed'] += not new['parse_success']
            counts[old['condition'] + '_rows'] += 1
            scores[pair, old['condition']] = int(correct)
    summary = {'mode': 'mock' if setup['mock'] else 'gpu', 'contract': setup, 'counts': counts,
               'pairs': len(originals), 'rerun_rows': len(repaired), 'rerun_batches': len(affected),
               'changed_rows_before_scoring': len(changed)}
    if not setup['mock']:
        # Include matched intervals at the full pre-specified denominator.
        from .statistics import stats
        old = {(r['pair_id'], r['condition']): int(bool(r['correct'])) for batch in batches.values() for r in batch}
        score_rows = {key: (old[key, 'M_S'], old[key, 'M_H'], scores[key, 'M_S'], scores[key, 'M_H'])
                      for key in originals}
        items = {key: row['parallel_id'] for key, row in originals.items()}
        summary['paired'] = stats(items, score_rows,
                                  {'Q-S1_minus_Q-S0': (2, 0), 'Q-H1_minus_Q-H0': (3, 1), 'Q-H1_minus_Q-S1': (3, 2)})
        if setup['split'] == 'heldout':
            ot = official_ot(setup['model'], originals)
            original_scores = {key: (*score_rows[key],
                                     int(bool(ot[key, 'M_S']['correct'])), int(bool(ot[key, 'M_H']['correct'])))
                               for key in originals}
            summary['heldout_vs_frozen_OT'] = stats(
                items, original_scores, {'Q-H1_minus_O': (3, 4), 'Q-H1_minus_T': (3, 5),
                                         'Q-S1_minus_O': (2, 4), 'Q-S1_minus_T': (2, 5)})
    a.write_json(out / 'summary.json', summary)
    print(json.dumps(counts))


def solver_backend(args, contract, old_hardware):
    if args.solver_repo:
        sys.path.insert(0, str(args.solver_repo.resolve() / '01_code/src'))
    if args.run:
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
    from mpr_crosslocale.inference.run_rel_followup import code_identity, predict_chunk
    from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions

    adapter = None
    if args.run:
        import torch
        from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter

        expected = {key: sha for key, sha in contract['code_sha256'].items() if key != 'run_method6.py'}
        if code_identity() != expected:
            raise ValueError('Solver source differs from the archived run. Use the frozen --solver-repo.')
        if not args.reuse_archive and (hardware_metadata() != old_hardware or software_versions() != contract['software_versions']):
            raise ValueError('Solver hardware or software differs. An old/new matched run is required for this environment.')
        torch.set_num_threads(3)
        config = contract['model_config'].copy()
        if args.snapshot:
            snap = args.snapshot.resolve()
            if snap.name != config['revision'] or not (snap / 'config.json').is_file():
                raise ValueError('The solver snapshot must match the pinned revision')
            config.update(model_id=str(snap), revision=None)
        adapter = _build_model_adapter(SimpleNamespace(attn_implementation=None, device_map='cuda:0'),
                                       config)
    options = SimpleNamespace(mock_model=args.mock, no_score_labels=False, seed=42,
                              data_root=args.data_root, strict_batch_size=contract['strict_batch_size'])
    return lambda chunk: predict_chunk(adapter, chunk, options, contract['model_config'], contract['system_prompt'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--split', choices=('heldout', 'main'), default='heldout')
    ap.add_argument('--model', choices=a.SOLVERS, required=True)
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument('--edits', type=Path)
    source.add_argument('--repair-plan', type=Path)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--run', action='store_true', help='Run frozen CUDA solver using existing checkpoint cache')
    mode.add_argument('--mock', action='store_true')
    ap.add_argument('--solver-repo', type=Path)
    ap.add_argument('--data-root', type=Path)
    ap.add_argument('--snapshot', type=Path, help='Existing pinned solver weights, including temporary study caches')
    ap.add_argument('--reuse-archive', action='store_true',
                    help='Keep the archived answers for unchanged inputs and use new answers for changed inputs')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--max-batches', type=int, default=2, help='Maximum batches for the CPU mock')
    args = ap.parse_args()
    if (args.run or args.mock) and (args.edits is None or args.out is None):
        ap.error('--run/--mock require --edits and --out')
    if args.run and (args.data_root is None or args.solver_repo is None):
        ap.error('--run requires --data-root and --solver-repo')
    originals = a.inputs(args.split)
    path = held_or_main_path(args.model, args.split)
    contract = a.git_json(path + '/run_contract.json')
    batches = archived_batches(path, originals)
    if args.repair_plan:
        plan = json.loads(args.repair_plan.read_text(encoding='utf-8'))
        if (plan['archive'], plan['split']) != (a.ARCHIVE, args.split):
            raise ValueError('Repair plan has a different archive or split')
        candidates = plan['candidate_pairs']
        changed = {(r['pair_id'], r['condition']): None for batch in batches.values() for r in batch
                   if r['pair_id'] in candidates}
    else:
        proposed = candidate_questions(args.edits, originals)
        changed = {(r['pair_id'], r['condition']): proposed[r['pair_id'], r['condition']]
                   for batch in batches.values() for r in batch
                   if (r['pair_id'], r['condition']) in proposed and
                   proposed[r['pair_id'], r['condition']] != r['question']}
    affected = {key: batch for key, batch in batches.items()
                if any((r['pair_id'], r['condition']) in changed for r in batch)}
    estimated = {'model': args.model, 'split': args.split, 'upper_bound': bool(args.repair_plan),
                 'changed_rows': len(changed), 'rerun_batches': len(affected),
                 'changed_by_condition': dict(Counter(c for _, c in changed)),
                 'baseline_batches': len(batches), 'rerun_rows': sum(map(len, affected.values()))}
    print(json.dumps(estimated))
    if not (args.run or args.mock):
        if args.out:
            a.write_json(a.output_dir(args.out) / 'plan.json', estimated)
        return
    if args.mock:
        if args.max_batches < 1:
            ap.error('--max-batches must be positive')
        affected = dict(list(affected.items())[:args.max_batches])
    if args.run:
        args.data_root = args.data_root.resolve()
        verify_images(args.data_root, originals, affected)
    first = next(iter(batches.values()))[0]
    with args.edits.open('rb') as stream:
        edits_sha = a.sha256_stream(stream)
    setup = {**estimated, 'mock': args.mock, 'archive': a.ARCHIVE, 'edits_sha256': edits_sha,
             'reuse_archive': args.reuse_archive,
             'snapshot': str(args.snapshot.resolve()) if args.snapshot else None,
             'batches': len(affected), 'baseline_fingerprint': contract['experiment_fingerprint'],
             'driver_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    solve(args.out, originals, batches, affected, changed, setup,
          lambda: solver_backend(args, contract, first['hardware']))


if __name__ == '__main__':
    main()
