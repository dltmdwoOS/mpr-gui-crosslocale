"""Score LaBSE, Gemma D and ambiguity-only Gemma fallback with the frozen Qwen solver."""
import argparse
from collections import Counter
from contextlib import ExitStack, closing, redirect_stderr, redirect_stdout
import gzip
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import traceback

from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits

from . import archive as a
from .diagnostics import mappings
from .embedding_match import accept, compatible, metric_counts, rank, rates
from .embedding_study import (DEFAULT as EMBEDDING, PREVIOUS, Transcript, digest, load, panels, prepare_cases,
                              stage_path)
from .gemma_d_heldout import DEFAULT as GEMMA
from .launch import (CACHE, HOME_DIR, ensure_images, image_manifest, launch_child, prepare_solver_source,
                     setup_environment, staged_model)
from .redesign import exclusive
from .redesign_score import P1, SOLVER, render
from .statistics import stats

DEFAULT = a.ARTIFACTS / 'labse_solver_study_v1'
POLICY = (-1., .10)
BASELINES = ('O', 'R_stem', 'F_stem')
NEW = ('LaBSE', 'Gemma_D', 'Hybrid')
CONTRASTS = [('LaBSE', 'O'), ('LaBSE', 'Gemma_D'), ('LaBSE', 'R_stem'), ('Gemma_D', 'O'),
             ('Hybrid', 'LaBSE'), ('Hybrid', 'O'), ('Hybrid', 'Gemma_D'), ('Hybrid', 'R_stem')]


def compose(row, patches):
    stem = row['question_stem']
    edits = [{'field': 'question_stem', 'start': start, 'end': end, 'text': stem[start:end],
              'replacement': target, 'span_id': f'{start}:{end}'} for (start, end), target in patches.items()]
    result = apply_edits(row, edits)
    return render(result['question_stem'], row['options'])


def fallback_patches(case, fast, blocked, gemma):
    """Preserve fast edits and take Gemma's stored choice only at an ambiguous offset."""
    added = {}
    eligible = set(case['inventory'].values())
    for pos in sorted(blocked & gemma.keys()):
        target = gemma[pos]
        if target not in eligible or not compatible(case['stem'][slice(*pos)], target):
            continue
        start, end = pos
        if not any(start < r and l < end for l, r in fast.keys() | added.keys()):
            added[pos] = target
    return added


def input_id(queue, pair, question):
    return a.text_hash(json.dumps([pair, queue['rows'][pair]['image_sha256'], question], ensure_ascii=False))


def ids(queue, arm):
    return {input_id(queue, p, question) for p, question in queue['arms'][arm].items()}


def read_labels(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        return dict(db.execute('SELECT id,label FROM predictions'))


def cached_baseline(frozen):
    queue = load(EMBEDDING / 'solver_queue.json')
    contract = load(EMBEDDING / 'solver/contract.json')
    result = load(EMBEDDING / 'solver/result.json')
    done = load(EMBEDDING / 'COMPLETE.json')
    if (not queue['fresh'] or tuple(queue['arms']) != BASELINES or done['mock'] or result != done['result']
            or contract['mock'] or contract['queue'] != a.text_hash(json.dumps(queue, ensure_ascii=False))
            or contract['solver'] != frozen['model_config'] or contract['batch_size'] != frozen['batch_size']
            or contract['solver_fingerprint'] != frozen['experiment_fingerprint']):
        raise ValueError('Stored O/R_stem/F_stem solver contract differs')
    labels = read_labels(EMBEDDING / 'solver/predictions.sqlite')
    if labels.keys() != set.union(*(ids(queue, c) for c in BASELINES)):
        raise ValueError('Stored solver queue and labels do not cover the same inputs')
    counts = [sum(labels[input_id(queue, p, t)] == queue['controls'][p]['gold']
                  for p, t in queue['arms'][c].items()) for c in BASELINES]
    if result['columns'] != list(BASELINES) or counts != result['overall']['correct']:
        raise ValueError('Stored solver labels do not reproduce the reported baseline')
    return queue, contract, labels


def make_queue(queue, mock):
    import numpy as np

    evaluation = panels(False)['evaluation']
    if queue['rows'].keys() != evaluation.keys():
        raise ValueError('Stored solver rows differ from the 112-item evaluation')
    gemma_plan = load(GEMMA / 'manifest.json')
    gemma_result = load(GEMMA / 'COMPLETE.json')
    if (gemma_plan['mock'] or gemma_plan['archive'] != a.ARCHIVE or gemma_result['phase'] != 'complete'
            or gemma_result['panels']['evaluation']['completed'] != len(evaluation)):
        raise ValueError('The real held-out Gemma D edit run must be complete')
    extraction_path = EMBEDDING / 'extractions.json'
    if gemma_plan['input_sha256'][str(extraction_path.relative_to(a.ROOT))] != digest(extraction_path):
        raise ValueError('Gemma D and LaBSE must use the same cached extractions')
    with gzip.open(GEMMA / 'new_edits.jsonl.gz', 'rt', encoding='utf-8') as stream:
        gemma_records = a.index(a.json_lines(stream), lambda r: r['pair_id'])
    cases = prepare_cases(evaluation, load(extraction_path), a.inventories('heldout'), mappings())
    if mock:
        item = next(case['item'] for case in cases if len(case['found']) >= 2)
        cases = [case for case in cases if case['item'] == item]
    selected = [c['pair_id'] for c in cases]
    with np.load(EMBEDDING / 'labse.npz', allow_pickle=False) as stored:
        bank = dict(zip(stored['texts'].tolist(), stored['matrix'], strict=True))

    arms = {**{arm: {p: queue['arms'][arm][p] for p in selected} for arm in BASELINES},
            **{arm: {} for arm in NEW}}
    routed = {}
    editor = {arm: Counter() for arm in NEW}
    t0 = time.perf_counter()
    for case in cases:
        p = case['pair_id']
        row = evaluation[p]
        original = queue['arms']['O'][p]
        reference = queue['arms']['R_stem'][p]
        expected = queue['rows'][p]
        if (render(row['question_stem'], row['options']) != original or
                (row['image_path'], row['image_sha256'], row['parallel_id']) !=
                (expected['image_path'], expected['image_sha256'], expected['parallel_id'])):
            raise ValueError(f'Different solver inputs at {p}')
        ranks = rank(case['stem'], case['found'], case['inventory'], bank)
        fast, holds = accept(ranks, POLICY)
        blocked = {pos for pos, reason in holds.items() if reason == 'ambiguous_candidate'}
        record = gemma_records.get(p)
        if record is None and case['found']:
            raise ValueError(f'Missing Gemma D matcher response at {p}')
        gemma = {}
        if record is not None:
            if record['options'] != row['options'] or any(e['field'] != 'question_stem' for e in record['edits']):
                raise ValueError(f'Gemma D changed the choices at {p}')
            gemma = {(e['start'], e['end']): e['replacement'] for e in record['edits']}
            if (not gemma.keys() <= case['found'] or
                    compose(row, gemma) != render(record['question_stem'], row['options'])):
                raise ValueError(f'Gemma D edits do not match the frozen extraction and output at {p}')
            calls = record['calls']
            duration = sum(c['runtime_ms'] for c in calls)
            editor['Gemma_D'].update(matching_calls=len(calls), matching_ms=duration)
            if blocked:
                editor['Hybrid'].update(matching_calls=len(calls), matching_ms=duration)
        added = fallback_patches(case, fast, blocked, gemma)
        if blocked:
            routed[p] = {'ambiguous_spans': len(blocked), 'gemma_applied_spans': len(added)}
        for arm, patch in (('LaBSE', fast), ('Gemma_D', gemma), ('Hybrid', fast | added)):
            text = compose(row, patch)
            arms[arm][p] = text
            editor[arm].update(metric_counts(case['required'], patch))
            editor[arm].update(exact_rstem=text == reference, changed_Rstem=original != reference,
                               exact_where_changed=original != reference and text == reference,
                               changed_where_Rstem_same=original == reference and text != original)
    for arm in NEW:
        editor[arm].setdefault('matching_calls', 0)
        editor[arm].setdefault('matching_ms', 0)
    report = {'pairs': len(selected), 'routed_pairs': len(routed),
              'routed_ambiguous_spans': sum(v['ambiguous_spans'] for v in routed.values()),
              'routed_applied_spans': sum(v['gemma_applied_spans'] for v in routed.values()),
              'cpu_seconds_cached_embeddings': time.perf_counter() - t0,
              'arms': {name: rates(counts) for name, counts in editor.items()}}
    combined = {'rows': {p: queue['rows'][p] for p in selected}, 'arms': arms,
                'controls': {p: queue['controls'][p] for p in selected},
                'contrasts': [list(c) for c in CONTRASTS], 'fresh': True}
    return combined, routed, report


def seed_journal(dest, seed, total):
    dest.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(dest / 'predictions.sqlite', timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS predictions (id TEXT PRIMARY KEY, label TEXT)')
        saved = dict(db.execute('SELECT id,label FROM predictions'))
        if not saved.keys() <= total or any(saved[k] != seed[k] for k in saved.keys() & seed.keys()):
            raise ValueError('Resume journal differs from the locked baseline')
        db.executemany('INSERT INTO predictions VALUES (?,?)', ((k, v) for k, v in seed.items() if k not in saved))
    return total - (saved.keys() | seed.keys())


def run(out, mode, log):
    frozen = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')
    old_queue, old_contract, cache = cached_baseline(frozen)
    queue, routed, editorial = make_queue(old_queue, mode == 'mock')
    old_ids = set.union(*(ids(queue, arm) for arm in BASELINES))
    seed = {k: cache[k] if mode != 'mock' else 'A' for k in old_ids}
    all_ids = set.union(*(ids(queue, arm) for arm in queue['arms']))
    pending = all_ids - seed.keys()
    combined_hash = a.text_hash(json.dumps(queue, ensure_ascii=False))
    plan = {'archive': a.ARCHIVE, 'mock': mode == 'mock', 'queue_sha256': combined_hash,
            'original_solver_contract': old_contract, 'margin': POLICY[1],
            'scope': 'Replay Gemma D only at LaBSE ambiguous_candidate offsets',
            'pairs': len(queue['rows']), 'baseline_predictions_reused': len(seed), 'new_solver_inputs': len(pending),
            'new_inputs_by_arm': {arm: len(ids(queue, arm) - seed.keys()) for arm in NEW},
            'new_for_first_experiment': len((ids(queue, 'LaBSE') | ids(queue, 'Gemma_D')) - seed.keys()),
            'routed_pairs': len(routed)}
    marker = out / 'manifest.json'
    queue_path = out / 'solver_queue.json'
    if marker.exists() and (load(marker) != plan or load(queue_path) != queue):
        raise ValueError('Stored inputs differ from this experiment. Choose a new output directory.')
    if not marker.exists():
        a.write_json(queue_path, queue)
        a.write_json(out / 'routed_pairs.json', routed)
        a.write_json(out / 'editor.json', editorial)
        a.write_json(marker, plan)
    print(f'{plan["pairs"]} pairs, {len(seed)} reused predictions, {len(pending)} new solver inputs; '
          f'{len(routed)} routed pairs', flush=True)
    if mode == 'plan' or (out / 'COMPLETE.json').is_file():
        return

    dest = out / 'solver'
    with ExitStack() as locks:
        if mode == 'run':
            for path in (GEMMA, EMBEDDING, PREVIOUS, P1):
                locks.enter_context(exclusive(path / '.run.lock', wait=True))
            from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions

            if (hardware_metadata(), software_versions()) != (old_contract['hardware'], old_contract['software']):
                raise ValueError('The current solver environment differs from the one used for saved predictions')
        todo = seed_journal(dest, seed, all_ids)
        if not (dest / 'result.json').is_file():
            src = prepare_solver_source(EMBEDDING / 'solver_source')
            command = ['--queue', queue_path, '--out', dest, '--data-root', a.ROOT]
            if mode == 'mock':
                command.append('--mock')
            elif todo:
                originals = a.inputs('heldout')
                ensure_images(image_manifest((originals[k] for k in queue['rows']), a.ROOT))
                snapshot = locks.enter_context(staged_model(frozen['model_config'], stage_path(out, SOLVER), 18))
                command.extend(('--snapshot', snapshot))
            print(f'Solver chunk progress in {out / "run.log"}', flush=True)
            launch_child('redesign_score', command, src / '01_code/src', log=log)
        solved = read_labels(dest / 'predictions.sqlite')
        if solved.keys() != all_ids:
            raise ValueError('The solver did not cover all planned inputs')
        result = load(dest / 'result.json')
        scores = {p: [int(solved[input_id(queue, p, queue['arms'][c][p])] == queue['controls'][p]['gold'])
                      for c in result['columns']] for p in queue['rows']}
        i, j = (result['columns'].index(c) for c in ('Hybrid', 'LaBSE'))
        keys = {p: queue['rows'][p]['parallel_id'] for p in routed}
        routed_solver = stats(keys, {p: scores[p] for p in keys}, {'Hybrid_minus_LaBSE': (i, j)})
        a.write_json(out / 'COMPLETE.json', {'plan': plan, 'editor': editorial, 'solver': result,
                     'scored_new_inputs': len(solved) - len(seed), 'solver_on_routed_pairs': routed_solver})
        print(f'Complete: {out / "COMPLETE.json"}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group(required=True)
    for mode in ('plan', 'run', 'mock'):
        action.add_argument('--' + mode, dest='mode', action='store_const', const=mode)
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    setup_environment()
    os.environ.update(HF_HUB_CACHE=str(CACHE / 'huggingface/hub'), HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
    out = (args.out or (DEFAULT.with_name(DEFAULT.name + '_mock') if args.mode == 'mock' else DEFAULT)).resolve()
    if not out.is_relative_to(HOME_DIR):
        p.error('Use an output path in the personal workspace')
    with exclusive(out / '.run.lock'), (out / 'run.log').open('a', encoding='utf-8', buffering=1) as log:
        with redirect_stdout(Transcript(sys.stdout, log)), redirect_stderr(Transcript(sys.stderr, log)):
            try:
                run(out, args.mode, log)
            except (Exception, KeyboardInterrupt):
                traceback.print_exc()
                return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
