"""P1. Replay frozen extraction, then run only the Qwen3 edits affected by the repair."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path

from followup_rel_4lang.method_dev import stem_refinement_2x2 as refinement
from . import archive as a
from .editor import by_source, editor_rules, edit_row, QWEN, qwen_backend, source_key, VALIDATOR, write_jsonl

FROZEN_INVENTORIES = a.EDIT.rsplit('/', 1)[0] + '/logs/inventories_heldout.jsonl.gz'


class NewPrompt(Exception):
    pass


def replay(row, record, repair, generate=None):
    attempts = iter(record['attempts'])

    def call(stage, role, system, user):
        old = next(attempts, None)
        if old is not None and (stage, role, system, user) == (
                old['stage'], old['role'], old['system_prompt'], old['user_prompt']):
            return old
        if generate is None:
            raise NewPrompt()
        return generate(stage, role, system, user)

    with editor_rules(repair=repair):
        return refinement.extract(row, call)


def atom_state(record):
    return tuple(record[k] for k in ('status', 'referents', 'errors'))


def read_extraction(split, local_path=None):
    if split == 'main':
        if local_path is None:
            raise ValueError('Main raw Qwen3 extraction attempts are absent from the archive. Supply frozen --main-extractions.')
        with a.local_rows(local_path) as stream:
            return a.index(a.json_lines(stream), lambda r: r['source_key'])
    with a.rows_from_git(a.EDIT + '/extractions.jsonl.gz') as stream:
        return a.index(stream, lambda r: r['source_key'])


def plan_repair(split, originals, local_path=None, generate=None, *, reuse_archive=False):
    representatives = by_source(originals.values())
    frozen = read_extraction(split, local_path)
    if frozen.keys() != representatives.keys():
        raise ValueError('Archived extraction keys differ from the locked corpus')
    revised = {}
    stats = Counter()
    if generate is not None and not reuse_archive:
        reference = next(iter(frozen.values()))['attempts'][0]
        if reference['software'] != generate.software or reference['hardware'] != generate.hardware:
            raise ValueError('The editor environment differs from the archived Qwen run. Use the original environment for a matched repair.')

    for key, row in representatives.items():
        record = frozen[key]
        if any(call['model_id'] != QWEN['model_id'] or call['revision'] != QWEN['revision']
               for call in record['attempts']):
            raise ValueError(f'Unexpected editor or revision in {key}')
        before = replay(row, record, False)
        if atom_state(before) != atom_state(record) or len(before['attempts']) != len(record['attempts']):
            raise ValueError(f'Strict replay did not reproduce the archived extraction {key}')
        stats['strict_failed'] += before['referents'] is None
        try:
            after = replay(row, record, True, generate)
        except NewPrompt:
            revised[key] = {'status': 'new_repair_prompt'}
            stats['new_repair_prompt'] += 1
            continue
        if before['referents'] != after['referents']:
            outcome = 'rescued' if before['referents'] is None else 'changed_valid'
            revised[key] = {'status': outcome, 'referents': after['referents']}
            stats[outcome] += 1
        stats['repaired_failed'] += after['referents'] is None
    pairs = {k: source_key(row) for k, row in originals.items() if source_key(row) in revised}
    return {'archive': a.ARCHIVE, 'validator': VALIDATOR, 'split': split,
            'sources': len(representatives), 'stats': stats, 'changed_sources': revised, 'candidate_pairs': pairs}


def verify_contract():
    frozen = a.git_json(a.EDIT + '/contract.json')
    for path, checksum in frozen['method_code_sha256'].items():
        with (a.ROOT / path).open('rb') as file:
            if a.sha256_stream(file) != checksum:
                raise ValueError(f'Historical editor code has changed at {path}')
    for path, field in ((a.PREP + '/heldout_inputs.jsonl.gz', 'inputs_sha256'),
                        (FROZEN_INVENTORIES, 'inventories_sha256')):
        if a.locked_input_hash(path) != frozen[field]:
            raise ValueError(f'Historical editor input mismatch at {path}')


def execute(split, originals, plan, backend, dest):
    original_inventory = a.inventories(split)
    if any(r['status'] == 'new_repair_prompt' for r in plan['changed_sources'].values()):
        raise ValueError('Changed repair prompts require model responses before editing')
    candidates = plan['candidate_pairs']
    with gzip.open(dest, 'wt', encoding='utf-8') as file, editor_rules(repair=True):
        for count, (pair_id, key) in enumerate(candidates.items(), 1):
            row = originals[pair_id]
            for scope in ('S', 'H'):
                result = edit_row(row, original_inventory[row['image_sha256']],
                                  plan['changed_sources'][key]['referents'], backend, scope)
                write_jsonl(file, {**result, 'scope': scope})
            backend.calls.clear()
            if count % 100 == 0 or count == len(candidates):
                print(f'Repaired editing {count}/{len(candidates)} pairs', flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--split', choices=('heldout', 'main'), default='heldout')
    ap.add_argument('--main-extractions', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--qwen-snapshot', type=Path, help='Explicitly enable CUDA editing using this existing pinned snapshot')
    ap.add_argument('--reuse-archive', action='store_true', help='Use frozen strict outputs as the baseline on the current device')
    args = ap.parse_args()
    verify_contract()
    originals = a.inputs(args.split)
    if args.split == 'main' and args.main_extractions is None:
        ap.error('the main raw extraction attempts are absent from Git. Supply --main-extractions')
    if args.split == 'heldout' and args.main_extractions is not None:
        ap.error('--main-extractions is for --split main')
    out = args.out
    contract = {'archive': a.ARCHIVE, 'validator': VALIDATOR, 'split': args.split,
                'reuse_archive': args.reuse_archive,
                'snapshot': str(args.qwen_snapshot.resolve()) if args.qwen_snapshot else None,
                'external_extraction_sha256': None, 'editor': QWEN,
                'executables_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                       for p in (Path(__file__), Path(__file__).with_name('editor.py'))}}
    if args.main_extractions:
        with args.main_extractions.open('rb') as stream:
            contract['external_extraction_sha256'] = a.sha256_stream(stream)
    out.mkdir(parents=True, exist_ok=True)
    locked = out / 'contract.json'
    if locked.exists():
        if json.loads(locked.read_text(encoding='utf-8')) != contract:
            raise ValueError('Use a new output directory for a different repair contract')
    elif any(out.iterdir()):
        raise ValueError('Output directory exists without a repair contract')
    else:
        a.write_json(locked, contract)
    final = out / 'candidate_edits.jsonl.gz'
    if args.qwen_snapshot and final.exists():
        print(f'Completed candidate edits already exist at {final}')
        return
    if args.qwen_snapshot:
        os.environ['HF_HUB_OFFLINE'] = '1'
    backend = qwen_backend(args.qwen_snapshot, out / 'cache') if args.qwen_snapshot else None
    plan = plan_repair(args.split, originals, args.main_extractions, backend, reuse_archive=args.reuse_archive)
    temporary = out / 'repair_plan.partial.json'
    a.write_json(temporary, plan)
    temporary.replace(out / 'repair_plan.json')
    print(dict(plan['stats']), len(plan['candidate_pairs']), 'candidate pairs')
    if backend is not None:
        partial = out / 'candidate_edits.partial.gz'
        execute(args.split, originals, plan, backend, partial)
        partial.replace(final)


if __name__ == '__main__':
    main()
