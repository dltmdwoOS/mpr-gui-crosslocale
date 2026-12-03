"""Score matched MCQs, with optional exact-input reuse of O and P1-S predictions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

from . import archive as a
from .solve_delta import archived_batches, candidate_questions, official_ot, solver_backend
from .statistics import stats


SOLVER = 'qwen3_vl_8b'
P1 = a.ARTIFACTS / 'p1p2_incremental_v1'


def render(stem, options):
    return stem + ' ' + ' '.join(f'{k}: {options[k]}' for k in 'ABCD')


def p1_inputs(base):
    source = P1 / 'p1_edit/candidate_edits.jsonl.gz'
    summary = json.loads((P1 / 'p1_solver/summary.json').read_text(encoding='utf-8'))
    with source.open('rb') as file:
        if a.sha256_stream(file) != summary['contract']['edits_sha256']:
            raise ValueError('P1 edit checksum mismatch')
    if summary['mode'] != 'gpu' or summary['contract']['model'] != SOLVER or summary['contract']['archive'] != a.ARCHIVE:
        raise ValueError('P1 solver and archive must match')
    proposed = candidate_questions(source, base)
    path = a.held_path(SOLVER, 'L')
    batches = archived_batches(path, base)
    ot = official_ot(SOLVER, base)
    uri = (P1 / 'p1_solver/predictions.sqlite').as_uri() + '?mode=ro&immutable=1'
    with sqlite3.connect(uri, uri=True) as db:
        replaced = {k: json.loads(s) for k, s in db.execute('SELECT batch_id,predictions FROM batches')}
    if len(replaced) != summary['rerun_batches']:
        raise ValueError('P1 SQLite journal is incomplete')
    controls = {k: {} for k in base}
    for key, batch in batches.items():
        new = replaced.get(key)
        if new and [r['input_id'] for r in new] != [r['input_id'] for r in batch]:
            raise ValueError(f'P1 journal differs from archived batch {key}')
        for n, old in enumerate(batch):
            if old['condition'] != 'M_S':
                continue
            k = old['pair_id']
            original = base[k]
            baseline = ot[k, 'M_S']
            text_o = render(original['question_stem'], original['options'])
            ps = proposed.get((k, 'M_S'), old['question'])
            if (baseline['question'], baseline['gold_answer']) != (text_o, old['gold_answer']):
                raise ValueError(f'P1 and O differ in original identity at {k}')
            chosen = new[n] if ps != old['question'] else old
            controls[k] = {'gold': old['gold_answer'], 'O': [text_o, baseline['parsed_generated_label']],
                           'P1_S': [ps, chosen['parsed_generated_label']]}
    if sum(c['P1_S'][1] == c['gold'] for c in controls.values()) != summary['counts']['M_S_new_correct']:
        raise ValueError('Rebuilt P1 scores disagree with completed summary')
    return controls


def run(args, *, frozen=None):
    at = time.monotonic()
    plan = json.loads(args.queue.read_text(encoding='utf-8'))
    rows, arms, controls = (plan[k] for k in ('rows', 'arms', 'controls'))
    columns = list(arms)
    if frozen is None:
        frozen = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')
    fresh = plan.get('fresh', False)
    key = {'mock': args.mock, 'queue': a.text_hash(json.dumps(plan, ensure_ascii=False)),
           'solver': frozen['model_config'], 'batch_size': frozen['batch_size']}
    if fresh and not args.mock:
        from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
        key.update(hardware=hardware_metadata(), software=software_versions(),
                   solver_fingerprint=frozen['experiment_fingerprint'])
    guard = args.out / 'contract.json'
    args.out.mkdir(parents=True, exist_ok=True)
    if guard.exists() and json.loads(guard.read_text(encoding='utf-8')) != key:
        raise ValueError('Solver queue or mode changed. Use a new output directory.')
    a.write_json(guard, key)
    labels, pending = {}, {}
    status = Counter()
    known_by_pair = {}
    for p, row in rows.items():
        known = {}
        if not fresh:
            o_text, o_label = controls[p]['O']
            s_text, s_label = controls[p]['P1_S']
            if o_text == s_text and o_label != s_label:
                status['archived_same_text_conflict'] += 1
            known = {s_text: s_label, o_text: o_label}
        known_by_pair[p] = known
        for name in columns:
            question = arms[name][p]
            code = a.text_hash(json.dumps([p, row['image_sha256'], question], ensure_ascii=False))
            labels[p, name] = code
            if question in known:
                continue
            pending[code] = {'pair_id': p, 'parallel_id': row['parallel_id'], 'image_path': row['image_path'],
                             'question': question, 'gold_answer': controls[p]['gold'], 'condition': 'redesign'}
    db_path = args.out / 'predictions.sqlite'
    with sqlite3.connect(db_path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS predictions (id TEXT PRIMARY KEY, label TEXT)')
        saved = dict(db.execute('SELECT id,label FROM predictions'))
        if not saved.keys() <= pending.keys():
            raise ValueError('Prediction journal has unexpected inputs')
        todo = [(code, row) for code, row in pending.items() if code not in saved]
        if todo:
            config = SimpleNamespace(run=not args.mock, mock=args.mock, data_root=args.data_root,
                                     solver_repo=None, snapshot=args.snapshot, reuse_archive=True)
            predict = solver_backend(config, frozen, None)
            count = frozen['batch_size']
            print(f'{len(todo)}/{len(pending)} distinct solver inputs pending', flush=True)
            for start in range(0, len(todo), count):
                chunk = todo[start:start + count]
                result = list(predict(chunk))
                if [x[0] for x in result] != [x[0] for x in chunk] or any(r['status'] != 'success' for _, _, r in result):
                    detail = next((r.get('error_message', '') for _, _, r in result if r['status'] != 'success'), '')
                    raise RuntimeError(f'Solver batch failed at {start}: {detail}')
                values = [(code, r['parsed_generated_label'] if r['parse_success'] else None) for code, _, r in result]
                with db:
                    db.executemany('INSERT INTO predictions VALUES (?,?)', values)
                saved.update(values)
                if start % (count * 100) == 0:
                    print(f'Solver {start + len(chunk)}/{len(todo)}', flush=True)
    scores = {}
    parsed = Counter()
    per_arm_new = Counter()
    for p in rows:
        known = known_by_pair[p]
        scores[p] = []
        for arm in columns:
            question = arms[arm][p]
            if not fresh and arm in ('O', 'P1_S'):
                label = controls[p][arm][1]
            elif question in known:
                label = known[question]
            else:
                per_arm_new[arm] += 1
                label = saved[labels[p, arm]]
            parsed[arm] += label is not None
            scores[p].append(int(label == controls[p]['gold']))
    contrasts = {f'{x}_minus_{y}': (columns.index(x), columns.index(y)) for x, y in plan['contrasts']}
    items = {k: v['parallel_id'] for k, v in rows.items()}
    groups = {name: [p for p, row in rows.items() if row['stratum'] == name]
              for name in sorted({r['stratum'] for r in rows.values()})}
    result = {'columns': columns, 'overall': stats(items, scores, contrasts),
              'strata': {k: stats({p: items[p] for p in ids}, {p: scores[p] for p in ids}, contrasts)
                         for k, ids in groups.items()},
              'distinct_new_inputs': len(saved), 'new_inputs_by_arm_before_deduplication': per_arm_new,
              'parsed': parsed, 'reused_prediction_diagnostics': status,
              'wall_seconds_this_invocation': time.monotonic() - at, 'mock': args.mock}
    if fresh:
        result['accuracy_pct'] = {name: round(100 * correct / len(rows), 3)
                                  for name, correct in zip(columns, result['overall']['correct'], strict=True)}
        for field in ('gui_language', 'text_dependency'):
            partition = {}
            for p, row in rows.items():
                partition.setdefault(str(row[field]), []).append(p)
            result['by_' + field] = {
                name: stats({p: items[p] for p in ids}, {p: scores[p] for p in ids}, contrasts)
                for name, ids in sorted(partition.items())
            }
    a.write_json(args.out / 'result.json', result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--queue', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--data-root', type=Path, required=True)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--mock', action='store_true')
    run(p.parse_args())
