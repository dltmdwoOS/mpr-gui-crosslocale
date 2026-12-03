"""Replay the extension with a shared JSON-fence rule and score only new inputs."""
import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3

from . import archive as a
from .diagnostics import mappings
from .editor import by_source, source_key, write_jsonl
from .launch import HOME_DIR, setup_environment
from .pilot import read_bundle
from .redesign import arm, exclusive, index_edits, metrics, score_stage
from .redesign_edit import edit, extract
from .redesign_score import P1, SOLVER


SOURCE = a.ARTIFACTS / 'redesign_overnight_v1'
FENCE = re.compile(r'\s*```(?:json)?[^\S\r\n]*\r?\n(?P<body>.*?)\r?\n[^\S\r\n]*```\s*', re.IGNORECASE | re.DOTALL)


def unwrap(raw):
    block = FENCE.fullmatch(raw)
    return block['body'] if block is not None else raw


class Replay:
    def __init__(self, record, audit):
        self.responses = iter(record['calls'])
        self.audit = audit

    def __call__(self, _stage, _role, _system, _user):
        stored = next(self.responses, None)
        if stored is None:
            raise ValueError('The replay needs a model response that was never recorded')
        raw = stored['raw_output']
        body = unwrap(raw)
        self.audit['calls_used'] += 1
        self.audit['fences_removed'] += body != raw
        return {**stored, 'raw_output': body}


def replay_d(folder, rows, inv, audit):
    saved = json.loads((folder / 'extractions.json').read_text(encoding='utf-8'))
    sources = by_source(rows.values())
    if saved.keys() != sources.keys():
        raise ValueError(f'Extraction coverage differs at {folder}')
    extractions = {}
    for k, row in sources.items():
        result = extract(row, Replay(saved[k], audit))
        if result['referents'] != saved[k]['referents']:
            raise ValueError(f'The names changed after unwrapping {k}. Stored matching prompts are insufficient.')
        extractions[k] = result
    old = index_edits(folder / 'D.jsonl.gz', rows)
    new = {k: edit(row, inv[row['image_sha256']], Replay(old[k], audit), 'D', extractions[source_key(row)])
           for k, row in rows.items()}
    audit['retries_avoided'] = sum(len(old[k]['calls']) - len(r['calls']) for k, r in new.items())
    audit['stem_changed_vs_strict'] = sum(r['question_stem'] != old[k]['question_stem'] for k, r in new.items())
    return new


def input_ids(plan):
    result = set()
    for k, source in plan['rows'].items():
        known = {plan['controls'][k][arm][0] for arm in ('O', 'P1_S')}
        result.update(a.text_hash(json.dumps([k, source['image_sha256'], arm[k]], ensure_ascii=False))
                      for arm in plan['arms'].values() if arm[k] not in known)
    return result


def prepare(out):
    manifest = json.loads((SOURCE / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['archive'] != a.ARCHIVE or manifest['mock']:
        raise ValueError('The source run must be the pinned real extension')
    if json.loads((SOURCE / '2_decision.json').read_text(encoding='utf-8'))['selected'] != 'D':
        raise ValueError('This replay is for the saved D extension')
    files = ['manifest.json', 'extension.json.gz', 'extension_queue.json', '2_decision.json',
             'extension_qwen/extractions.json', 'extension_qwen/D.jsonl.gz', 'extension_qwen/options.jsonl.gz',
             'extension_gemma/extractions.json', 'extension_gemma/D.jsonl.gz']
    identity = {}
    for path in [SOURCE / f for f in files] + [Path(__file__), Path(__file__).with_name('redesign_edit.py')]:
        with path.open('rb') as stream:
            identity[str(path)] = a.sha256_stream(stream)
    guard = out / 'source_identity.json'
    if guard.is_file() and json.loads(guard.read_text(encoding='utf-8')) != identity:
        raise ValueError('Source files or replay implementation changed. Use a new output directory.')
    old = json.loads((SOURCE / 'extension_queue.json').read_text(encoding='utf-8'))
    bundle, _ = read_bundle(SOURCE / 'extension.json.gz')
    rows = a.index(bundle['rows'], lambda r: r['pair_id'])
    inv = a.index(bundle['inventories'], lambda r: r['image_sha256'])
    if rows.keys() != old['rows'].keys() or any(r[f] != old['rows'][k][f] for k, r in rows.items()
                                               for f in ('parallel_id', 'image_path', 'image_sha256')):
        raise ValueError('Extension bundle and solver queue differ')
    audits = {name: Counter() for name in ('Q', 'G', 'Q_options')}
    q, g = (replay_d(SOURCE / f'extension_{backend}', rows, inv, audits[name])
            for name, backend in (('Q', 'qwen'), ('G', 'gemma')))
    qopt = index_edits(SOURCE / 'extension_qwen/options.jsonl.gz', rows)
    options = {k: edit(row, inv[row['image_sha256']], Replay(qopt[k], audits['Q_options']), 'options', None)
               for k, row in rows.items()}
    if (arm(rows, q) != old['arms']['Q'] or arm(rows, q, options) != old['arms']['Q_opt'] or
            arm(rows, rows, options) != old['arms']['G_opt'] or old['arms']['G'] != old['arms']['O']):
        raise ValueError('The repaired Gemma contrast requires unchanged Qwen controls and a strict Gemma fallback')
    plan = {**old, 'arms': {**old['arms'], 'G': arm(rows, g), 'G_opt': arm(rows, g, options),
                            'O_opt': arm(rows, rows, options)},
            'contrasts': [*old['contrasts'], ['O_opt', 'O'], ['G_opt', 'O_opt']]}
    prev_ids, next_ids = input_ids(old), input_ids(plan)
    ref = mappings()
    strata = manifest['panels']['extension']['items']
    report = {'n_items': len(strata), 'pairs': len(rows), 'replay': audits,
              'new_vs_original_queue': len(next_ids - prev_ids), 'shared_with_original_queue': len(next_ids & prev_ids),
              'distinct_inputs_beyond_O_and_P1_S': len(next_ids),
              'G_changed_vs_O': sum(plan['arms']['G'][k] != plan['arms']['O'][k] for k in rows),
              'quality': {name: metrics(rows, records, ref, inv, strata, fields)
                          for name, records, fields in (('Q', q, ('question_stem',)), ('G', g, ('question_stem',)),
                                                        ('Q_options', options, tuple('ABCD')))}}
    tmp = out / 'gemma_edits.partial.gz'
    with gzip.open(tmp, 'wt', encoding='utf-8') as stream:
        for row in g.values():
            write_jsonl(stream, row)
    tmp.replace(out / 'gemma_edits.jsonl.gz')
    a.write_json(out / 'queue.json', plan)
    a.write_json(out / 'replay.json', report)
    a.write_json(guard, identity)
    return old, plan, report


def seed(out, old, plan):
    prior = SOURCE / 'extension_solve'
    contract = json.loads((prior / 'contract.json').read_text(encoding='utf-8'))
    frozen = a.git_json(a.held_path(SOLVER, 'L') + '/run_contract.json')
    if (contract['mock'] or contract['queue'] != a.text_hash(json.dumps(old, ensure_ascii=False)) or
            contract['solver'] != frozen['model_config'] or contract['batch_size'] != frozen['batch_size']):
        raise ValueError('Original extension solver contract differs from the replay')
    with sqlite3.connect((prior / 'predictions.sqlite').as_uri() + '?mode=ro', uri=True) as db:
        existing = dict(db.execute('SELECT id,label FROM predictions'))
    expected = input_ids(old)
    if not existing.keys() <= expected or ((prior / 'result.json').exists() and existing.keys() != expected):
        raise ValueError('Original extension journal has unexpected coverage')
    pending = input_ids(plan)
    reused = {k: v for k, v in existing.items() if k in pending}
    dest = out / 'extension_solve'
    dest.mkdir(exist_ok=True)
    with sqlite3.connect(dest / 'predictions.sqlite') as db:
        db.execute('CREATE TABLE IF NOT EXISTS predictions (id TEXT PRIMARY KEY, label TEXT)')
        current = dict(db.execute('SELECT id,label FROM predictions'))
        if any(k in current and current[k] != v for k, v in reused.items()):
            raise ValueError('Original and replay prediction journals disagree')
        db.executemany('INSERT OR IGNORE INTO predictions VALUES (?,?)', reused.items())
    a.write_json(out / 'reuse.json', {'reused_extension_predictions': len(reused),
                                    'new_predictions_needed': len(pending - (current.keys() | reused.keys())),
                                    'original_extension_finished': (prior / 'result.json').is_file()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare', action='store_true')
    mode.add_argument('--run', action='store_true')
    parser.add_argument('--out', type=Path, default=a.ARTIFACTS / 'redesign_gemma_replay_v1')
    args = parser.parse_args()
    args.mock = False
    out = args.out.resolve()
    if (not out.is_relative_to(HOME_DIR) or out.is_relative_to(SOURCE) or SOURCE.is_relative_to(out) or
            out.is_relative_to(P1) or P1.is_relative_to(out)):
        parser.error('Set a separate output directory inside the personal workspace')
    setup_environment()
    with exclusive(out / '.run.lock'):
        old, plan, report = prepare(out)
        print(f"{report['pairs']} pairs replayed. {report['new_vs_original_queue']} inputs absent from the original queue.", flush=True)
        if args.run and not (out / 'extension_solve/result.json').is_file():
            with exclusive(SOURCE / '.run.lock', wait=True), exclusive(P1 / '.run.lock', wait=True):
                seed(out, old, plan)
                os.environ.update(HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
                score_stage(out, 'extension', out / 'queue.json', args)


if __name__ == '__main__':
    main()
