"""Independent P1 edit, P1 solve and P2 editor-pilot units using the archive baseline."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
from types import SimpleNamespace

from . import archive as a
from .editor import QWEN
from .gemma_cuda import GEMMA_CUDA
from .launch import (HOME_DIR, CACHE, complete_snapshot, launch_child, prepare_solver_source,
                     setup_environment, staged_model)
from .pilot import prepare, read_bundle
from .repair import plan_repair, verify_contract

SOLVER = 'qwen3_vl_8b'
STOPPED = a.ARTIFACTS / 'p1p2_b200_v1' / 'p1' / 'heldout' / 'strict' / 'contract.json'


def stopped_qwen_snapshot(spec):
    if spec['model_id'] != QWEN['model_id'] or not STOPPED.is_file():
        return None
    record = json.loads(STOPPED.read_text(encoding='utf-8'))
    path = Path(record['snapshot']).resolve()
    if (path.name == spec['revision'] and path.is_relative_to(CACHE.resolve()) and
            complete_snapshot(path)):
        return path
    return None


@contextmanager
def model(spec, out, name, gib):
    existing = stopped_qwen_snapshot(spec)
    if existing is not None:
        print(f'Reusing the staged Qwen snapshot at {existing}', flush=True)
        yield existing
        return
    stage = CACHE / 'mpr-p1p2-stages' / a.text_hash(str(out))[:20] / name
    with staged_model(spec, stage, gib) as snapshot:
        yield snapshot


def plan(out):
    verify_contract()
    originals = a.inputs('heldout')
    result = plan_repair('heldout', originals)
    path = out / 'p1_cpu_plan' / 'repair_plan.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    a.write_json(path, result)
    print(dict(result['stats']), f'{len(result["candidate_pairs"])} candidate pairs in {path}', flush=True)
    delta = out / 'p1_upper_delta'
    if (delta / 'plan.json').is_file():
        print((delta / 'plan.json').read_text(encoding='utf-8'), flush=True)
    else:
        launch_child('solve_delta', ['--model', SOLVER, '--repair-plan', path, '--out', delta])


def p1_edit(out):
    dest = out / 'p1_edit'
    edits = dest / 'candidate_edits.jsonl.gz'
    if not edits.is_file():
        with model(QWEN, out, 'qwen', 17) as snapshot:
            launch_child('repair', ['--reuse-archive', '--qwen-snapshot', snapshot, '--out', dest])
    delta = out / 'p1_exact_delta'
    if (delta / 'plan.json').is_file():
        print((delta / 'plan.json').read_text(encoding='utf-8'), flush=True)
    else:
        launch_child('solve_delta', ['--model', SOLVER, '--edits', edits, '--out', delta])


def p1_solve(out):
    edits = out / 'p1_edit' / 'candidate_edits.jsonl.gz'
    delta = out / 'p1_exact_delta' / 'plan.json'
    if not edits.is_file() or not delta.is_file():
        raise ValueError('Complete p1-edit before starting p1-solve')
    dest = out / 'p1_solver'
    if (dest / 'summary.json').is_file():
        print(f'Completed results at {dest / "summary.json"}', flush=True)
        return
    spec = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')['model_config']
    source = prepare_solver_source(out / 'solver_source')
    args = ['--model', SOLVER, '--edits', edits, '--solver-repo', source, '--data-root', a.ROOT,
            '--out', dest, '--run', '--reuse-archive']
    if not json.loads(delta.read_text(encoding='utf-8'))['changed_rows']:
        launch_child('solve_delta', args)
        return
    with model(spec, out, SOLVER, 18) as snapshot:
        launch_child('solve_delta', [*args, '--snapshot', snapshot])


def p2_pilot(out, items):
    work = out / f'p2_pilot_{items}items'
    bundle = work / 'bundle'
    if not (bundle / 'protocol.json').is_file():
        prepare(SimpleNamespace(items=items, out=bundle))
    frozen, _ = read_bundle(bundle / 'pilot.json.gz')
    if len({r['parallel_id'] for r in frozen['rows']}) != items:
        raise ValueError('Pilot bundle size differs from the selected unit')
    q, g = work / 'qwen', work / 'gemma'
    for backend, spec, dest, gib in [('qwen', QWEN, q, 17), ('gemma-cuda', GEMMA_CUDA, g, 25)]:
        if (dest / 'complete.json').is_file() and (dest / 'stress/complete.json').is_file():
            continue
        with model(spec, work, backend, gib) as snapshot:
            common = ['edit', '--backend', backend, '--snapshot', snapshot, '--cache', dest / 'cache']
            launch_child('pilot', [*common, '--bundle', bundle / 'pilot.json.gz', '--out', dest])
            launch_child('pilot', [*common, '--bundle', bundle / 'stress.json.gz', '--out', dest / 'stress', '--extraction-only'])
    for name, jobs, dest in [('pilot', [q, g], work / 'comparison'),
                             ('stress', [q / 'stress', g / 'stress'], work / 'stress_comparison')]:
        if not (dest / 'comparison.json').is_file():
            launch_child('pilot', ['compare', '--bundle', bundle / f'{name}.json.gz', '--runs', *jobs, '--out', dest])
    print(f'Editor-only results at {work / "comparison"}', flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('unit', choices=('plan', 'p1-edit', 'p1-solve', 'p2-pilot'))
    ap.add_argument('--out', type=Path, default=a.ARTIFACTS / 'p1p2_incremental_v1')
    ap.add_argument('--items', type=int, default=6, help='Main semantic items for p2-pilot')
    args = ap.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(HOME_DIR) or not 1 <= args.items <= 158:
        ap.error('Use a personal workspace path and 1–158 pilot items')
    setup_environment()
    if args.unit != 'plan':
        os.environ.update(HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
    out.mkdir(parents=True, exist_ok=True)
    with (out / '.run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.unit == 'plan':
            plan(out)
        elif args.unit == 'p1-edit':
            p1_edit(out)
        elif args.unit == 'p1-solve':
            p1_solve(out)
        else:
            p2_pilot(out, args.items)


if __name__ == '__main__':
    main()
