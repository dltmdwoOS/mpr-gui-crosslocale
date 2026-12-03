"""Run the three-phase occurrence-free editing study, in order and resumably."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
import fcntl
import json
import os
from pathlib import Path
import random
import time

from . import archive as a
from .diagnostics import coverage, expected, mappings, norm
from .editor import QWEN, source_key
from .gemma_cuda import GEMMA_CUDA
from .incremental import model
from .launch import (HOME_DIR, check_runtime, ensure_images, image_manifest, launch_child,
                     prepare_solver_source, setup_environment, write_bundle)
from .redesign_edit import EXTRACT, JOINT, MATCH, MAX_TOKENS, OPTIONS
from .redesign_score import P1, SOLVER, p1_inputs, render


SEED = 20261129
QUOTAS = {'screen': {'single': 24, 'multiple': 24, 'none': 12},
          'extension': {'single': 12, 'multiple': 18, 'none': 6}}


def choose_panels(originals, inv, refs, quotas):
    groups = defaultdict(list)
    bins = defaultdict(list)
    strata, repeated = {}, defaultdict(list)
    for row in originals.values():
        groups[row['parallel_id']].append(row)
    for item in sorted(groups):
        rows = groups[item]
        n = max(len(refs[item]['spans'][r['source_language']]['question_stem']) for r in rows)
        stratum = 'none' if not n else 'single' if n == 1 else 'multiple'
        covered = [coverage(t, set(inv[r['image_sha256']]['visible_strings'])) in ('exact', 'normalized')
                   for r in rows for t in expected(r, refs[item]).values() if t is not None]
        strata[item] = stratum
        if any(r['question_stem'].count(s['text']) > 1 for r in rows
               for s in refs[item]['spans'][r['source_language']]['question_stem']):
            repeated[stratum].append(item)
        else:
            bins[stratum, bool(covered and sum(covered) / len(covered) >= 0.8)].append(item)
    rng = random.Random(SEED)
    for values in [*bins.values(), *repeated.values()]:
        rng.shuffle(values)
    result = {}
    for panel, sizes in quotas.items():
        picked = set()
        for stratum in sizes:
            pool = repeated[stratum]
            reserve = min((len(pool) + 1) // 2 if panel == 'screen' else len(pool), sizes[stratum])
            for _ in range(reserve):
                picked.add(pool.pop())
        for stratum, count in sizes.items():
            count -= sum(strata[item] == stratum for item in picked)
            pools = [bins[stratum, False], bins[stratum, True]]
            if sum(map(len, pools)) < count:
                raise ValueError(f'Insufficient semantic items in {stratum}')
            for n in range(count):
                pool = pools[n % 2] or pools[(n + 1) % 2]
                picked.add(pool.pop())
        result[panel] = {k: r for k, r in sorted(originals.items()) if r['parallel_id'] in picked}
    if {r['parallel_id'] for r in result['screen'].values()} & {r['parallel_id'] for r in result['extension'].values()}:
        raise ValueError('Semantic items overlap between panels')
    return result, strata


def index_edits(path, rows):
    with a.local_rows(path) as file:
        edits = a.index(a.json_lines(file), lambda r: r['pair_id'])
    if edits.keys() != rows.keys():
        raise ValueError(f'Missing or unexpected edited inputs in {path}')
    return edits


def baseline_edits(rows):
    with a.rows_from_git(a.EDIT + '/rewrite_L-D-S.jsonl.gz') as file:
        result = a.index((r for r in file if r['pair_id'] in rows), lambda r: r['pair_id'])
    with a.local_rows(P1 / 'p1_edit/candidate_edits.jsonl.gz') as file:
        for r in a.json_lines(file):
            if r['scope'] == 'S' and r['pair_id'] in rows:
                result[r['pair_id']] = r
    if result.keys() != rows.keys():
        raise ValueError('P1 S edits do not cover this panel')
    return result


def targets(row, reference, fields):
    source = reference['spans'][row['source_language']]
    target = {(f, s['ref_id']): s['text'] for f in fields for s in reference['spans'][row['gui_language']][f]}
    return {(f, s['start'], s['end']): target[f, s['ref_id']]
            for f in fields for s in source[f] if (f, s['ref_id']) in target}


def metrics(rows, edit, ref, inv, strata, fields):
    groups = defaultdict(Counter)
    for p, row in rows.items():
        targets_in_row = targets(row, ref[row['parallel_id']], fields)
        patches = {(e['field'], e['start'], e['end']): e['replacement'] for e in edit[p]['edits']}
        inventory = set(inv[row['image_sha256']]['visible_strings'])
        match = sum(k in targets_in_row and norm(v) == norm(targets_in_row[k]) for k, v in patches.items())
        aligned = sum(norm(patches[f, l, end]) == norm(t) if (f, l, end) in patches else
                      norm((row['question_stem'] if f == 'question_stem' else row['options'][f])[l:end]) == norm(t)
                      and not any(f == g and l < b and a < end for g, a, b in patches)
                      for (f, l, end), t in targets_in_row.items())
        swaps = sum(k in targets_in_row and norm(t) != norm(targets_in_row[k]) and
                    any(j != k and norm(v) == norm(t) for j, v in targets_in_row.items())
                    for k, t in patches.items())
        for g in ('all', strata[row['parallel_id']], 'gui_' + row['gui_language']):
            groups[g].update(rows=1, required=len(targets_in_row), applied=len(patches), matching=match,
                             aligned=aligned, possible_swaps=swaps, no_edit=not patches,
                             reference_in_ocr=sum(coverage(t, inventory) in ('exact', 'normalized')
                                                  for t in targets_in_row.values()))
    return {k: {**c, 'mapping_precision': c['matching'] / max(1, c['applied']),
                'alignment_recall': c['aligned'] / max(1, c['required'])} for k, c in groups.items()}


def editor_cost(folder, mode, edit, rows):
    calls = [c for r in edit.values() for c in r['calls']]
    ext = {}
    if mode == 'D':
        ext = json.loads((folder / 'extractions.json').read_text(encoding='utf-8'))
    extraction = [c for r in ext.values() for c in r['calls']]
    errors = Counter()
    for row in edit.values():
        errors.update(row['errors'])
    extract_ms = {k: sum(c['runtime_ms'] for c in r['calls']) for k, r in ext.items()}
    durations = sorted(sum(c['runtime_ms'] for c in r['calls']) + extract_ms.get(source_key(rows[p]), 0)
                       for p, r in edit.items())
    pct = lambda p: durations[round((len(durations) - 1) * p)] if durations else None
    return {'extract_calls': len(extraction), 'edit_calls': len(calls), 'edit_rows': len(edit),
            'retry_calls': sum(max(0, len(r['calls']) - 1) for r in edit.values()) + len(extraction) - len(ext),
            'cached_calls': sum(c['cache_hit'] for c in calls + extraction),
            'input_tokens': sum(c['input_tokens'] for c in calls + extraction),
            'output_tokens': sum(c['output_tokens'] for c in calls + extraction),
            'token_cap_hits': sum(c['output_limit_reached'] for c in calls + extraction),
            'editor_seconds': sum(c['runtime_ms'] for c in calls + extraction) / 1000,
            'single_pair_editor_compute_p50_ms': pct(.50), 'single_pair_editor_compute_p95_ms': pct(.95),
            'errors': dict(errors)}


def score_queue(path, rows, controls, strata, texts, comparisons):
    original = {k: controls[k]['O'][0] for k in rows}
    repaired = {k: controls[k]['P1_S'][0] for k in rows}
    a.write_json(path, {'rows': {k: {f: r[f] for f in ('image_path', 'image_sha256', 'parallel_id')} |
                                      {'stratum': strata[r['parallel_id']]} for k, r in rows.items()},
                        'controls': {k: controls[k] for k in rows},
                        'arms': {'O': original, 'P1_S': repaired, **texts}, 'contrasts': comparisons})


def arm(rows, stem, opts=None):
    return {k: render(stem[k]['question_stem'], (opts or rows)[k]['options']) for k in rows}


def edit_stage(out, panel, modes, backend, args):
    dest = out / f'{panel}_{backend}'
    if all((dest / f'{mode}.jsonl.gz').is_file() for mode in modes):
        return dest
    spec = QWEN if backend == 'qwen' else GEMMA_CUDA
    cm = nullcontext(None) if args.mock else model(spec, out, backend, 17 if backend == 'qwen' else 25)
    with cm as snapshot:
        child = ['--bundle', out / f'{panel}.json.gz', '--backend', backend, '--modes', *modes,
                 '--out', dest, '--cache', out / 'call_cache' / backend]
        launch_child('redesign_edit', [*child, '--mock'] if args.mock else [*child, '--snapshot', snapshot])
    return dest


def score_stage(out, panel, q, args):
    dest = out / f'{panel}_solve'
    result = dest / 'result.json'
    if not result.is_file():
        spec = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')['model_config']
        if not args.mock:
            plan = json.loads(q.read_text(encoding='utf-8'))
            new_joint = any(plan['arms'][name][p] not in {plan['controls'][p][c][0] for c in ('O', 'P1_S')}
                            for name in plan['arms'] for p in plan['rows'])
        cm = nullcontext(None) if args.mock or not new_joint else model(spec, out, SOLVER, 18)
        src = prepare_solver_source(out / 'solver_source')
        with cm as snapshot:
            cmd = ['--queue', q, '--out', dest, '--data-root', a.ROOT]
            if args.mock:
                cmd.append('--mock')
            elif snapshot is not None:
                cmd.extend(['--snapshot', snapshot])
            launch_child('redesign_score', cmd, src / '01_code/src')
    return json.loads(result.read_text(encoding='utf-8'))


def decision(screen, timing, diagnostic):
    delta, low, _ = screen['overall']['effects_pp']['J_minus_D']
    d, j = (timing[k]['editor_seconds'] for k in ('D', 'J'))
    ratio = j / d if d else None
    poor = {}
    for k in ('D', 'J'):
        c = diagnostic[k]['all']
        poor[k] = (c['applied'] - c['matching']) / c['rows']
    extra_poor = poor['J'] - poor['D']
    use_j = ratio is not None and delta >= -1.0 and low >= -2.0 and ratio <= 0.85 and extra_poor <= .02
    return {'selected': 'J' if use_j else 'D', 'J_minus_D_pp': delta, 'J_minus_D_ci_low': low,
            'J_over_D_editor_time': ratio, 'J_minus_D_mapping_mismatches_per_pair': extra_poor,
            'J_screening_rule': 'point >= -1 pp, 95% lower >= -2 pp, time ratio <= 0.85, mismatches/pair increase <= .02'}


@contextmanager
def exclusive(path, wait=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as lock:
        last = 0
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not wait:
                    raise RuntimeError(f'Run already active: {path}') from None
                if time.monotonic() - last >= 60:
                    print('Waiting for the existing P1/P2 job to release its GPU run lock', flush=True)
                    last = time.monotonic()
                time.sleep(10)
        yield


def run(out, panels, strata, refs, inv, original, args):
    print('1/3: editing-only comparison on the screen panel', flush=True)
    rows = panels['screen']
    screen = edit_stage(out, 'screen', ('D', 'J'), 'qwen', args)
    screen_edits = {k: index_edits(screen / f'{k}.jsonl.gz', rows) for k in ('D', 'J')}
    editor = {k: editor_cost(screen, k, v, rows) for k, v in screen_edits.items()}
    diagnostic = {k: metrics(rows, v, refs, inv, strata, ('question_stem',))
                  for k, v in {'P1_S': baseline_edits(rows), **screen_edits}.items()}
    a.write_json(out / '1_editor.json', {'quality': diagnostic, 'timing': editor, 'mock': args.mock})

    print('2/3: paired O, P1-S, D-S and J-S on the same screen panel', flush=True)
    controls = p1_inputs(original)
    queue = out / 'screen_queue.json'
    score_queue(queue, rows, controls, strata, {k: arm(rows, v) for k, v in screen_edits.items()},
                [('D', 'O'), ('J', 'O'), ('P1_S', 'O'), ('D', 'P1_S'), ('J', 'P1_S'), ('J', 'D')])
    second = score_stage(out, 'screen', queue, args)
    selection = decision(second, editor, diagnostic)
    a.write_json(out / '2_decision.json', selection)

    mode = selection['selected']
    print(f'3/3: {mode} on the disjoint extension, selective options and Gemma comparisons', flush=True)
    rows = panels['extension']
    qdir = edit_stage(out, 'extension', (mode, 'options'), 'qwen', args)
    gdir = edit_stage(out, 'extension', (mode,), 'gemma', args)
    q, g, option = (index_edits(p, rows) for p in (qdir / f'{mode}.jsonl.gz', gdir / f'{mode}.jsonl.gz',
                                                  qdir / 'options.jsonl.gz'))
    edits = {'Q': arm(rows, q), 'G': arm(rows, g), 'Q_opt': arm(rows, q, option), 'G_opt': arm(rows, g, option)}
    a.write_json(out / '3_editor.json', {'selected': mode, 'mock': args.mock, 'quality': {
        k: metrics(rows, v, refs, inv, strata, fields) for k, v, fields in (
            ('Q', q, ('question_stem',)), ('G', g, ('question_stem',)), ('Q_options', option, tuple('ABCD')))},
        'timing': {'Q': editor_cost(qdir, mode, q, rows), 'G': editor_cost(gdir, mode, g, rows),
                   'Q_options': editor_cost(qdir, 'options', option, rows)}})
    queue = out / 'extension_queue.json'
    score_queue(queue, rows, controls, strata, edits,
                [('Q', 'O'), ('G', 'O'), ('Q', 'P1_S'), ('G', 'Q'), ('Q_opt', 'Q'),
                 ('G_opt', 'G'), ('Q_opt', 'O'), ('G_opt', 'O'), ('G_opt', 'Q_opt')])
    third = score_stage(out, 'extension', queue, args)
    a.write_json(out / 'COMPLETE.json', {'mock': args.mock, 'selection': selection, 'screen': second,
                                        'extension': third})
    print(f'Completed all three phases at {out / "COMPLETE.json"}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--plan', action='store_true')
    modes.add_argument('--run', action='store_true')
    modes.add_argument('--mock', action='store_true')
    p.add_argument('--out', type=Path, default=a.ARTIFACTS / 'redesign_overnight_v1')
    args = p.parse_args()
    setup_environment()
    out = args.out.resolve()
    if not out.is_relative_to(HOME_DIR):
        p.error('Use an output path in the personal workspace')
    ref, inv, original = mappings(), a.inventories('heldout'), a.inputs('heldout')
    quota = {g: dict.fromkeys(s, 1) for g, s in QUOTAS.items()} if args.mock else QUOTAS
    panels, strata = choose_panels(original, inv, ref, quota)
    code = {}
    for name in ('redesign.py', 'redesign_edit.py', 'redesign_score.py', 'editor.py', 'gemma_cuda.py', 'solve_delta.py'):
        with Path(__file__).with_name(name).open('rb') as file:
            code[name] = a.sha256_stream(file)
    manifest = {'archive': a.ARCHIVE, 'seed': SEED, 'quota': quota, 'code': code, 'token_caps': MAX_TOKENS,
                'editors': [QWEN, GEMMA_CUDA], 'mock': args.mock, 'panels': {g: {
                    'items': {k: strata[k] for k in sorted({r['parallel_id'] for r in rows.values()})},
                    'pair_ids': list(rows), 'pairs': len(rows)} for g, rows in panels.items()}}
    with exclusive(out / '.run.lock'):
        contract = out / 'manifest.json'
        if contract.is_file() and json.loads(contract.read_text(encoding='utf-8')) != manifest:
            raise ValueError('Manifest differs. Use a new --out.')
        if (out / 'COMPLETE.json').is_file():
            print(f'Already complete at {out / "COMPLETE.json"}', flush=True)
            return
        a.write_json(contract, manifest)
        a.write_json(out / 'prompts.json', {'extract': EXTRACT, 'match': MATCH, 'joint': JOINT, 'options': OPTIONS})
        for g, rows in panels.items():
            write_bundle(out / f'{g}.json.gz', 'heldout', rows)
            print(f'{g}: {len(manifest["panels"][g]["items"])} semantic items, {len(rows)} pairs', flush=True)
        if args.plan:
            print(f'Frozen selection at {contract}', flush=True)
            return
        if args.mock:
            run(out, panels, strata, ref, inv, original, args)
            return
        with exclusive(P1 / '.run.lock', wait=True):
            os.environ.update(HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
            check_runtime()
            from huggingface_hub import get_hf_file_metadata, hf_hub_url
            from huggingface_hub.errors import GatedRepoError
            try:
                get_hf_file_metadata(hf_hub_url(GEMMA_CUDA['model_id'], 'config.json', revision=GEMMA_CUDA['revision']))
            except GatedRepoError as exc:
                raise RuntimeError('Accept the Gemma license and authenticate in the personal HF_HOME before running.') from exc
            ensure_images(image_manifest((r for panel in panels.values() for r in panel.values()), a.ROOT))
            run(out, panels, strata, ref, inv, original, args)


if __name__ == '__main__':
    main()
