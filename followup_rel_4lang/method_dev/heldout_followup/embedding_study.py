"""Calibrate OCR retrieval and compare automatic stem edits against R_stem."""
import argparse
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import gzip
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time
import traceback

from . import archive as a
from .launch import (CACHE, HF_CACHE, HOME_DIR, MODEL_PATTERNS, check_runtime, complete_snapshot, ensure_images,
                     image_manifest, launch_child, prepare_solver_source, setup_environment, staged_model)

DEFAULT = a.ARTIFACTS / 'rstem_embedding_v1'
PREVIOUS = a.ARTIFACTS / 'redesign_overnight_v1'
SOLVER = 'qwen3_vl_8b'
CONTRASTS = [('A', 'R_stem'), ('R_stem', 'O'), ('A', 'O'), ('F_stem', 'R_stem')]


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as file:
        return a.sha256_stream(file)


def panels(mock):
    from .pilot import read_bundle

    base = a.inputs('heldout')
    chosen = load(PREVIOUS / 'manifest.json')
    if chosen['archive'] != a.ARCHIVE or chosen['mock']:
        raise ValueError('The real screen and extension manifests are required')
    used = set()
    parts = {}
    for name, size in [('screen', (60, 1790)), ('extension', (36, 1065))]:
        rows, _ = read_bundle(PREVIOUS / f'{name}.json.gz')
        ids = {r['parallel_id'] for r in rows['rows']}
        pair_ids = {r['pair_id'] for r in rows['rows']}
        if (len(ids), len(pair_ids)) != size or used & ids or any(r != base[r['pair_id']] for r in rows['rows']):
            raise ValueError(f'Frozen {name} inputs differ from the hold-out archive')
        if ids != set(chosen['panels'][name]['items']) or pair_ids != set(chosen['panels'][name]['pair_ids']):
            raise ValueError(f'Frozen {name} bundle and manifest differ')
        part = {k: r for k, r in sorted(base.items()) if r['parallel_id'] in ids}
        if part.keys() != pair_ids:
            raise ValueError('Selection omitted a mismatch direction')
        parts[name] = part
        used.update(ids)
    test = {k: r for k, r in sorted(base.items()) if r['parallel_id'] not in used}
    if (len({r['parallel_id'] for r in test.values()}), len(test)) != (112, 3345):
        raise ValueError('Unexpected primary evaluation set')
    selected = {'calibration': parts['screen'], 'evaluation': test}
    if mock:
        for name, part in selected.items():
            items = sorted({r['parallel_id'] for r in part.values()})[:3]
            selected[name] = {k: r for k, r in part.items() if r['parallel_id'] in items}
    return selected


def controls(rows, refs):
    from .diagnostics import expected
    from .redesign_score import render

    conditions = {}
    with a.rows_from_git(a.DATA + '/conditions_6lang.jsonl.gz') as file:
        for row in file:
            if row['pair_id'] in rows and row['condition'] in ('O', 'R', 'F'):
                key = row['pair_id'], row['condition']
                if key in conditions:
                    raise ValueError(f'Duplicate condition {key}')
                conditions[key] = row
    result = {}
    for key, original in rows.items():
        o, r, f = (conditions[key, name] for name in ('O', 'R', 'F'))
        for condition in (o, r, f):
            for field in ('parallel_id', 'gui_language', 'option_order'):
                if condition[field] != original[field]:
                    raise ValueError(f'Condition {field} differs for {key}')
            root, _, image = original['image_path'].partition('/')
            if root not in ('followup_rel_4lang', 'followup_rel_6lang') or condition['image_path'] != image:
                raise ValueError(f'Condition image differs for {key}')
            if condition['query_language'] != original['source_language'] or condition['gold_answer'] != o['gold_answer']:
                raise ValueError(f'Condition language or label differs for {key}')
        if (original['question_stem'], original['options']) != (o['question_stem'], o['options']):
            raise ValueError(f'Original question or options differ for {key}')
        if o['gold_answer'] not in original['options']:
            raise ValueError(f'Invalid solver label at {key}')
        stem = o['question_stem']
        for (left, right), text in sorted(expected(original, refs[original['parallel_id']]).items(), reverse=True):
            if text is not None:
                stem = stem[:left] + text + stem[right:]
        if stem != r['question_stem']:
            raise ValueError(f'R is not reproduced by the mapped stem replacements for {key}')
        result[key] = {'gold': o['gold_answer'], 'text_dependency': o['text_dependency'],
                       **{k: render(v['question_stem'], o['options']) for k, v in
                          (('O', o), ('R_stem', r), ('F_stem', f))}}
    return result


def cached_gemma(spec, out):
    repo = 'models--' + spec['model_id'].replace('/', '--')
    standard = HF_CACHE / repo / 'snapshots' / spec['revision']
    if standard.resolve().is_relative_to(HF_CACHE) and complete_snapshot(standard):
        print(f'Reusing the existing Gemma snapshot at {standard}', flush=True)
        return standard
    # Earlier completed snapshots remain valid read-only sources.
    root = CACHE / 'mpr-p1p2-stages'
    for marker in sorted(root.glob('*/*/owner.json')):
        stage = marker.parent
        if stage == stage_path(out, 'gemma') or stage.resolve() != stage or stage.stat().st_uid != os.getuid():
            continue
        snapshot = stage / repo / 'snapshots' / spec['revision']
        if snapshot.is_dir() and snapshot.resolve() == snapshot and complete_snapshot(snapshot):
            if load(marker) == {'uid': os.getuid(), 'model': spec['model_id'], 'revision': spec['revision']}:
                print(f'Reusing the existing Gemma snapshot at {snapshot}', flush=True)
                return snapshot
    return None


def stage_path(out, name):
    return CACHE / 'mpr-p1p2-stages' / a.text_hash(str(out))[:20] / name


def extract_all(rows, out, mock):
    from followup_rel_4lang.method_dev.editor_matrix import LIMITS

    from .editor import by_source
    from .gemma_cuda import GEMMA_CUDA, GemmaCudaEditor
    from .redesign_edit import MAX_TOKENS, extract, mock_backend

    sources = by_source(rows.values())
    path = out / 'extractions.json'
    if path.is_file():
        saved = load(path)
        if saved.keys() != sources.keys():
            raise ValueError('Saved extraction inputs differ from the frozen study')
        return saved
    with ExitStack() as stack:
        if mock:
            backend = mock_backend
        else:
            check_runtime()
            snapshot = cached_gemma(GEMMA_CUDA, out)
            if snapshot is None:
                snapshot = stack.enter_context(staged_model(GEMMA_CUDA, stage_path(out, 'gemma'), 25))
            backend = GemmaCudaEditor(snapshot, out / 'extraction_cache')
        LIMITS['study_extract'] = MAX_TOKENS['study_extract']
        result = {}
        for index, (key, row) in enumerate(sources.items(), 1):
            result[key] = extract(row, backend)
            if index % 50 == 0 or index == len(sources):
                print(f'Gemma extraction {index}/{len(sources)} source inputs', flush=True)
        # Release CUDA before staging or loading the next model.
        del backend
        if not mock:
            import gc
            import torch

            gc.collect()
            torch.cuda.empty_cache()
        a.write_json(path, result)
    return result


def prepare_cases(rows, extraction, inv, refs):
    from .diagnostics import expected, norm, stem_spans
    from .editor import source_key
    from .embedding_match import inventory_labels
    from .redesign_edit import locate

    cases = []
    for row in rows.values():
        stem = row['question_stem']
        reference = refs[row['parallel_id']]
        source_spans = {(s['start'], s['end']) for s in stem_spans(reference, row['source_language'])}
        required = {pos: norm(value) for pos, value in expected(row, reference).items()
                    if value is not None and norm(value) != norm(stem[slice(*pos)])}
        found = {locate(stem, name) for name in extraction[source_key(row)]['referents']} - {None}
        evidence = inv[row['image_sha256']]
        if evidence['gui_language'] != row['gui_language']:
            raise ValueError(f'OCR evidence language mismatch at {row["pair_id"]}')
        cases.append({'pair_id': row['pair_id'], 'item': row['parallel_id'], 'gui_language': row['gui_language'],
                      'stem': stem, 'required': required, 'source_spans': source_spans, 'found': found,
                      'inventory': inventory_labels(evidence['visible_strings'])})
    return cases


def vector_bank(name, spec, texts, out, mock):
    import numpy as np
    from .embedding_match import encode

    path = out / f'{name}.npz'
    if not path.exists():
        if mock:
            rng = np.random.default_rng(42)
            matrix = rng.normal(size=(len(texts), 32)).astype(np.float32)
            matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
        else:
            dense = ('2_Dense/model.safetensors',) if name == 'labse' else ()
            required = ('model.safetensors', *dense)
            patterns = [*MODEL_PATTERNS, *dense]
            print(f'Encoding with {spec["model_id"]} on CPU', flush=True)
            with staged_model(spec, stage_path(out, name), 2, patterns=patterns, required=required) as snapshot:
                matrix = encode(texts, spec, snapshot)
        temporary = path.with_suffix('.partial')
        with temporary.open('wb') as file:
            np.savez(file, texts=np.array(texts), matrix=matrix)
        temporary.replace(path)
    with np.load(path, allow_pickle=False) as cache:
        matrix = cache['matrix']
        if cache['texts'].tolist() != texts or len(matrix) != len(texts) or not np.isfinite(matrix).all():
            raise ValueError(f'Invalid vector cache: {path}')
    return dict(zip(texts, matrix, strict=True))


def rank_cases(cases, vectors, diagnostic=False):
    from .embedding_match import rank

    for case in cases:
        stem, labels = case['stem'], case['inventory']
        data = {**case, 'ranked': rank(stem, case['found'], labels, vectors)}
        if diagnostic:
            data['gold_ranked'] = rank(stem, case['source_spans'], labels, vectors)
            data['removed_ranked'] = {
                pos: rank(stem, {pos}, {k: t for k, t in labels.items() if k != target}, vectors)[pos]
                for pos, target in case['required'].items() if target in labels and pos in case['found']
            }
        yield data


def calibrate_and_edit(cases, out, mock):
    from .embedding_match import ENCODERS, calibrate, diagnose

    cache = out / 'calibration.json'
    texts = sorted({text for group in cases.values() for case in group
                    for text in (*case['inventory'].values(),
                                 *(case['stem'][slice(*p)] for p in case['found'] | case['source_spans']))})
    if not cache.exists():
        audit = {}
        for name, spec in ENCODERS.items():
            bank = vector_bank(name, spec, texts, out, mock)
            audit[name] = calibrate(list(rank_cases(cases['calibration'], bank)))
            print(f'{name} calibration: {audit[name]["out_of_fold"]}', flush=True)
            del bank
        valid = {k: v for k, v in audit.items() if v['selected_policy'] is not None}
        selected = max(valid, key=lambda k: valid[k]['out_of_fold']['substitution_recall'], default=None)
        if 'labse' in valid and (valid[selected]['out_of_fold']['substitution_recall'] -
                                valid['labse']['out_of_fold']['substitution_recall'] <= .01):
            selected = 'labse'
        policy = audit[selected]['selected_policy'] if selected else None
        if mock:
            # Exercise the automatic arm even when meaningless mock vectors fail calibration.
            selected, policy = 'labse', [.50, 0]
        a.write_json(cache, {'encoders': audit, 'selected': selected, 'policy': policy, 'mock': mock})
    selection = load(cache)
    chosen = selection['selected']
    if not chosen:
        print('Neither encoder passed calibration. Evaluating O, R_stem and F_stem.', flush=True)
        return selection, {}
    print(f'Frozen matcher {chosen} with score/margin gates {selection["policy"]}', flush=True)
    bank = vector_bank(chosen, ENCODERS[chosen], texts, out, mock)
    report, details = diagnose(rank_cases(cases['evaluation'], bank, diagnostic=True), selection['policy'])
    a.write_json(out / 'editor_diagnostics.json', report)
    path = out / 'editor_diagnostics.jsonl.gz'
    temporary = path.with_suffix('.partial.gz')
    with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
        for key, spans in details.items():
            stream.write(json.dumps({'pair_id': key, 'spans': spans}, ensure_ascii=False) + '\n')
    temporary.replace(path)
    return selection, details


def score_queue(rows, baselines, cases, details, auto):
    from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits
    from .redesign_score import render

    columns = ['O', 'R_stem', *(['A'] if auto else []), 'F_stem']
    arms = {name: {} for name in columns}
    group = {}
    counts = {case['pair_id']: len(case['source_spans']) for case in cases}
    for key, row in rows.items():
        fixed = baselines[key]
        for name in ('O', 'R_stem', 'F_stem'):
            arms[name][key] = fixed[name]
        n = counts[key]
        group[key] = {f: row[f] for f in ('image_path', 'image_sha256', 'parallel_id', 'gui_language')}
        group[key].update(stratum='none' if n == 0 else 'single' if n == 1 else 'multiple',
                          text_dependency=fixed['text_dependency'])
        if auto:
            edits = [{'field': 'question_stem', 'start': s['start'], 'end': s['end'], 'text': s['text'],
                      'replacement': s['applied'], 'span_id': f'{s["start"]}:{s["end"]}'}
                     for s in details[key] if s['applied'] is not None]
            stem = apply_edits(row, edits)['question_stem']
            arms['A'][key] = render(stem, row['options'])
    return {'rows': group, 'arms': arms, 'controls': {k: {'gold': v['gold']} for k, v in baselines.items()},
            'contrasts': [c for c in CONTRASTS if set(c) <= set(columns)], 'fresh': True}


def run(out, args, log):
    from .diagnostics import mappings
    from .embedding_match import ENCODERS, GRID, MIN_APPLIED, PRECISION, SEED
    from .gemma_cuda import GEMMA_CUDA
    from .redesign_edit import EXTRACT, MAX_TOKENS
    from .redesign import exclusive
    from .redesign_score import P1

    complete = out / 'COMPLETE.json'
    if not args.plan and complete.is_file():
        existing = load(complete)
        if existing['mock'] != args.mock:
            raise ValueError('Completed run has a different mode. Use a new --out.')
        print(f'Already complete: {complete}', flush=True)
        return
    selected = panels(args.mock)
    refs = mappings()
    evaluation = selected['evaluation']
    baseline = controls(evaluation, refs)
    if load(PREVIOUS / 'prompts.json')['extract'] != EXTRACT:
        raise ValueError('Extraction prompt differs from the validated Qwen/Gemma comparison')
    spec = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')['model_config']
    here = Path(__file__).parent
    manifest = {'archive': a.ARCHIVE, 'mock': args.mock, 'extract_prompt': EXTRACT,
                'extract_max_output_tokens': MAX_TOKENS['study_extract'], 'gemma': GEMMA_CUDA,
                'calibration': {'precision_target': PRECISION, 'minimum_applied': MIN_APPLIED,
                                'folds': 5, 'seed': SEED, 'policy_grid': GRID, 'labse_tie_pp': 1},
                'encoders': ENCODERS, 'solver': spec, 'primary_contrast': CONTRASTS[0],
                'panels': {name: {'pair_ids': list(rows), 'items': sorted({r['parallel_id'] for r in rows.values()})}
                           for name, rows in selected.items()},
                'software': {name: importlib.metadata.version(name)
                             for name in ('numpy', 'torch', 'transformers', 'safetensors')},
                'code': {name: digest(here / name) for name in ('embedding_study.py', 'embedding_match.py',
                         'redesign_edit.py', 'gemma_cuda.py', 'gemma_mlx.py', 'launch.py', 'redesign_score.py',
                         'solve_delta.py', 'statistics.py', 'diagnostics.py')}}
    # Use one JSON representation for comparison with a previous invocation.
    manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    file = out / 'manifest.json'
    if file.exists() and load(file) != manifest:
        raise ValueError('Study manifest changed. Use a new --out.')
    a.write_json(file, manifest)
    for name, panel in manifest['panels'].items():
        print(f'{name}: {len(panel["items"])} items, {len(panel["pair_ids"])} pairs', flush=True)
    if args.plan:
        files = image_manifest(evaluation.values(), a.ROOT)
        unique = sum(len({v[k] for k in ('O', 'R_stem', 'F_stem')}) for v in baseline.values())
        print(f'{sum(p.is_file() for p in files)}/{len(files)} evaluation images available', flush=True)
        print(f'{unique} distinct O/R_stem/F_stem inputs before the automatic arm', flush=True)
        return
    inventory = a.inventories('heldout')
    # Existing methods acquire their own run lock before the shared P1/P2 lock.
    with ExitStack() as locks:
        if not args.mock:
            for path in (PREVIOUS / '.run.lock', P1 / '.run.lock'):
                locks.enter_context(exclusive(path, wait=True))
        print('1/3 Gemma source-name extraction', flush=True)
        extraction = extract_all(selected['calibration'] | evaluation, out, args.mock)
        extraction_summary = {
            'source_inputs': len(extraction),
            'parse_failures': sum(r['parse_failed'] for r in extraction.values()),
            'rejected_names': sum(r['rejected_names'] for r in extraction.values()),
            'calls': sum(len(r['calls']) for r in extraction.values()),
        }
        print(f'Extraction summary: {extraction_summary}', flush=True)
        print('2/3 CPU OCR ranking, calibration and evaluation edits', flush=True)
        cases = {name: prepare_cases(rows, extraction, inventory, refs) for name, rows in selected.items()}
        selection, details = calibrate_and_edit(cases, out, args.mock)
        queue = score_queue(evaluation, baseline, cases['evaluation'], details, bool(selection['selected']))
        path = out / 'solver_queue.json'
        if path.is_file() and load(path) != json.loads(json.dumps(queue)):
            raise ValueError('Solver inputs changed after queue creation')
        a.write_json(path, queue)
        print('3/3 Matched Qwen3-VL-8B solver', flush=True)
        dest = out / 'solver'
        if not (dest / 'result.json').is_file():
            src = prepare_solver_source(out / 'solver_source')
            command = ['--queue', path, '--out', dest, '--data-root', a.ROOT]
            if args.mock:
                command.append('--mock')
            else:
                ensure_images(image_manifest(evaluation.values(), a.ROOT))
                snapshot = locks.enter_context(staged_model(spec, stage_path(out, SOLVER), 18))
                command.extend(('--snapshot', snapshot))
            print(f'Solver progress is being written to {out / "run.log"}', flush=True)
            launch_child('redesign_score', command, src / '01_code/src', log=log)
        a.write_json(out / 'COMPLETE.json', {'mock': args.mock, 'matcher': selection['selected'],
                     'extraction': extraction_summary,
                     'policy': selection['policy'], 'result': load(dest / 'result.json')})
        print(f'Completed {out / "COMPLETE.json"}', flush=True)


class Transcript:
    def __init__(self, terminal, file):
        self.terminal, self.file = terminal, file

    def write(self, message):
        self.file.write(message)
        return self.terminal.write(message)

    def flush(self):
        self.file.flush()
        self.terminal.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_mutually_exclusive_group(required=True)
    for mode in ('plan', 'run', 'mock'):
        steps.add_argument('--' + mode, action='store_true')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    setup_environment()
    os.environ.update(HF_HUB_CACHE=str(CACHE / 'huggingface/hub'), HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
    out = (args.out or (DEFAULT.with_name(DEFAULT.name + '_mock') if args.mock else DEFAULT)).resolve()
    if not out.is_relative_to(HOME_DIR):
        parser.error('Use a personal workspace output path')
    from .redesign import exclusive

    with exclusive(out / '.run.lock'), (out / 'run.log').open('a', encoding='utf-8', buffering=1) as log:
        with redirect_stdout(Transcript(sys.stdout, log)), redirect_stderr(Transcript(sys.stderr, log)):
            print(time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime()), 'starting', flush=True)
            try:
                run(out, args, log)
            except (Exception, KeyboardInterrupt):
                traceback.print_exc()
                return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
