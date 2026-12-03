"""P2 editing-only pilot. Prepare the same text/OCR input for both backends."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import random

from followup_rel_4lang.method_dev import stem_refinement_2x2 as refinement
from . import archive as a
from .diagnostics import coverage, diagnose, expected, mappings
from .editor import GEMMA, LANGUAGES, QWEN, VALIDATOR, by_source, edit_row, editor_rules, qwen_backend, source_key, write_jsonl
from .gemma_cuda import GEMMA_CUDA

STRICT_VALIDATOR = 'archived-strict-occurrence'


def select_items(originals, inv, ref, count):
    item_pairs = defaultdict(list)
    for row in originals.values():
        item_pairs[row['parallel_id']].append(row)
    features = {}
    for item, rows in item_pairs.items():
        targets = [(t, r) for r in rows for t in expected(r, ref[item]).values() if t is not None]
        available = sum(coverage(t, set(inv[r['image_sha256']]['visible_strings'])) in ('exact', 'normalized')
                        for t, r in targets)
        coverage_rate = available / len(targets)
        option_chars = sum(len(s) for r in rows for s in r['options'].values()) / (4 * len(rows))
        features[item] = coverage_rate, option_chars
    coverage_cut, length_cut = (sorted(v[i] for v in features.values())[len(features) // 2] for i in (0, 1))
    bins = defaultdict(list)
    for item, (rate, length) in sorted(features.items()):
        bins[rate >= coverage_cut, length >= length_cut].append(item)
    rng = random.Random(20261128)
    order = [items[:] for _, items in sorted(bins.items())]
    for batch in order:
        rng.shuffle(batch)
    selected = []
    while len(selected) < count:
        for batch in order:
            if batch and len(selected) < count:
                selected.append(batch.pop())
    return set(selected), {'coverage_median': coverage_cut, 'option_chars_median': length_cut,
                           'strata': {str(k): len(set(v) & set(selected)) for k, v in bins.items()}}


def stress_inputs():
    # Synthetic text used only for structural checks, with exact source substrings known by construction.
    examples = {
        'en': ('Between “Settings” and “Search”, which button is visible?', ('Settings', 'Search')),
        'zh': ('在“设置”和“搜索”之间可以看到哪个按钮？', ('设置', '搜索')),
        'th': ('ระหว่าง “การตั้งค่า” กับ “ค้นหา” เห็นปุ่มใด', ('การตั้งค่า', 'ค้นหา')),
        'ru': ('Какая кнопка видна между «Настройки» и «Поиск»?', ('Настройки', 'Поиск')),
        'fr': ('Quel bouton apparaît entre « Paramètres » et « Rechercher » ?', ('Paramètres', 'Rechercher')),
        'ja': ('「設定」と「検索」の間にどのボタンがありますか？', ('設定', '検索')),
    }
    originals, refs = [], {}
    for language, (stem, names) in examples.items():
        for tag, question, targets in (('distinct', stem, names),
                                        ('repeated', stem.replace(names[1], names[0]), (names[0], names[0]))):
            key = f'synthetic-{tag}-{language}'
            gui = 'en' if language != 'en' else 'zh'
            row = {'pair_id': key, 'parallel_id': key, 'source_language': language, 'gui_language': gui,
                   'question_stem': question, 'options': dict(zip('ABCD', ('A1', 'B2', 'C3', 'D4'))),
                   'option_order': list('ABCD'), 'image_path': f'synthetic/{gui}.png',
                   'image_sha256': a.text_hash('synthetic: ' + gui)}
            originals.append(row)
            spans = []
            for n, name in enumerate(targets):
                start = question.index(name, spans[-1][1] if spans else 0)
                spans.append([start, start+len(name)])
            refs[source_key(row)] = spans
    inventories = [{'image_sha256': a.text_hash('synthetic: ' + gui), 'gui_language': gui,
                    'status': 'success', 'visible_strings': strings}
                   for gui, strings in (('en', ['Search', 'Settings']), ('zh', ['搜索', '设置']))]
    return originals, inventories, refs


def prepare(args):
    originals, inv = a.inputs('main'), a.inventories('main')
    available = len({r['parallel_id'] for r in originals.values()})
    if not 1 <= args.items <= available:
        raise ValueError(f'--items must be between 1 and {available}')
    selected, features = select_items(originals, inv, mappings(), args.items)
    rows = [r for r in originals.values() if r['parallel_id'] in selected]
    inventories = [inv[i] for i in sorted({r['image_sha256'] for r in rows})]
    synthetic, synthetic_inv, known = stress_inputs()
    out = a.output_dir(args.out)
    bundle = {'archive': a.ARCHIVE, 'name': 'main-pilot', 'rows': rows, 'inventories': inventories}
    stress = {'archive': a.ARCHIVE, 'name': 'synthetic-extraction', 'rows': synthetic,
              'inventories': synthetic_inv}
    for name, value in [('pilot.json.gz', bundle), ('stress.json.gz', stress)]:
        with gzip.open(out / name, 'wt', encoding='utf-8') as file:
            json.dump(value, file, ensure_ascii=False, separators=(',', ':'))
    a.write_json(out / 'protocol.json', {'items': sorted(selected), 'pairs': len(rows), 'seed': 20261128,
                                        'features': features, 'stress_expected_offsets': known})
    print(f'{len(selected)} main items, {len(rows)} pairs and {len(synthetic)} synthetic extraction cases')


def mock_editor():
    from followup_rel_4lang.method_dev.editor_matrix_backend import TextEditor
    # Test the workflow without the backend constructor, which collects runtime metadata.
    def call(stage, role, system, user, image=None):
        data = json.JSONDecoder().raw_decode(user[user.index('{'):])[0]
        if stage.startswith('extract'):
            raw = TextEditor._mock(stage, user)
        else:
            refs = {r['span_id']: None for r in data['referents']}
            response = {'translations': refs}
            if stage == 'matrix_H':
                response['options'] = data['options']
            raw = json.dumps(response, ensure_ascii=False)
        return {'raw_output': raw, 'runtime_ms': 0, 'cache_hit': False, 'stage': stage,
                'execution_mode': 'mock', 'output_limit_reached': False, 'output_tokens': 0}
    return call


def read_bundle(path):
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        bundle = json.load(stream)
    if bundle['archive'] != a.ARCHIVE or bundle['name'] not in ('main-pilot', 'synthetic-extraction', 'main-all', 'heldout'):
        raise ValueError('Unexpected pilot bundle provenance')
    return bundle, a.text_hash(json.dumps(bundle, ensure_ascii=False, sort_keys=True))


def run(args):
    bundle, bundle_hash = read_bundle(args.bundle)
    if args.backend == 'mock' and args.snapshot:
        raise ValueError('CPU mock does not use a checkpoint')
    if args.backend != 'mock' and args.snapshot is None:
        raise ValueError('Real editing requires a local pinned --snapshot')
    if args.use_extractions and args.extraction_only:
        raise ValueError('Choose an extraction-only run or reuse a prior extraction')
    if bundle['name'] == 'synthetic-extraction' and not args.extraction_only:
        raise ValueError('Synthetic stress cases are extraction-only')
    originals = a.index(bundle['rows'], lambda r: r['pair_id'])
    inv = a.index(bundle['inventories'], lambda r: r['image_sha256'])
    if not originals:
        raise ValueError('Pilot bundle is empty')
    sources = by_source(originals.values())
    external_sha = None
    if args.use_extractions:
        with args.use_extractions.open('rb') as stream:
            external_sha = a.sha256_stream(stream)
    validator = STRICT_VALIDATOR if args.strict_occurrence else VALIDATOR
    cache = args.cache or args.out / 'cache'
    runtime = None
    if args.backend in ('qwen', 'gemma-cuda'):
        from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
        runtime = {'hardware': hardware_metadata(), 'software': software_versions()}
    contract = {'snapshot': str(args.snapshot.resolve()) if args.snapshot else None, 'bundle': bundle['name'],
                'input_sha256': bundle_hash, 'validator': validator, 'runtime': runtime,
                'backend': args.backend, 'editor': {'qwen': QWEN, 'gemma': GEMMA, 'gemma-cuda': GEMMA_CUDA}.get(args.backend),
                'extraction_only': args.extraction_only, 'external_extraction_sha256': external_sha,
                'code': {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                         for name in ('pilot.py', 'editor.py', 'gemma_mlx.py', 'gemma_cuda.py')}}
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    contract_path = out / 'contract.json'
    if contract_path.exists():
        if json.loads(contract_path.read_text(encoding='utf-8')) != contract:
            raise ValueError('Pilot output belongs to a different run contract')
        if (out / 'complete.json').exists():
            print(f'Completed pilot at {out}')
            return
    elif any(out.iterdir()):
        raise ValueError('Pilot output directory already exists without a run contract')
    if args.backend == 'qwen':
        os.environ['HF_HUB_OFFLINE'] = '1'
        backend = qwen_backend(args.snapshot, cache)
    elif args.backend == 'gemma-cuda':
        from .gemma_cuda import GemmaCudaEditor
        backend = GemmaCudaEditor(args.snapshot, cache)
    elif args.backend == 'gemma':
        from .gemma_mlx import GemmaTextEditor
        backend = GemmaTextEditor(args.snapshot, cache)
    else:
        backend = mock_editor()
    a.write_json(contract_path, contract)
    with editor_rules(repair=not args.strict_occurrence):
        if args.use_extractions:
            parent = json.loads((args.use_extractions.parent / 'contract.json').read_text(encoding='utf-8'))
            if (not (args.use_extractions.parent / 'complete.json').exists() or
                    parent['input_sha256'] != bundle_hash or parent['validator'] != validator or
                    (parent['backend'] == 'mock') != (args.backend == 'mock')):
                raise ValueError('External extraction must be from the same inputs and validation mode')
            with gzip.open(args.use_extractions, 'rt', encoding='utf-8') as stream:
                extractions = a.index(a.json_lines(stream), lambda r: r['source_key'])
            if extractions.keys() != sources.keys():
                raise ValueError('External extraction source keys are incomplete')
        else:
            extractions = {}
            for number, (key, row) in enumerate(sources.items(), start=1):
                extractions[key] = {'source_key': key, **refinement.extract(row, backend)}
                if hasattr(backend, 'calls'):
                    backend.calls.clear()
                if number % 250 == 0:
                    print(f'{out.name} extraction {number}/{len(sources)}', flush=True)
        partial = out / 'extractions.partial.gz'
        with gzip.open(partial, 'wt', encoding='utf-8') as stream:
            for value in extractions.values():
                write_jsonl(stream, value)
        partial.replace(out / 'extractions.jsonl.gz')
        if not args.extraction_only:
            partial = out / 'edits.partial.gz'
            with gzip.open(partial, 'wt', encoding='utf-8') as stream:
                for number, (key, row) in enumerate(originals.items(), start=1):
                    refs = extractions[source_key(row)]['referents']
                    for scope in ('S', 'H'):
                        write_jsonl(stream, {**edit_row(row, inv[row['image_sha256']], refs, backend, scope),
                                             'scope': scope})
                    if hasattr(backend, 'calls'):
                        backend.calls.clear()
                    if number % 250 == 0:
                        print(f'{out.name} editing {number}/{len(originals)} pairs', flush=True)
            partial.replace(out / 'edits.jsonl.gz')
    print(args.backend, Counter(r['status'] for r in extractions.values()))
    a.write_json(out / 'complete.json', {'sources': len(sources), 'pairs': len(originals)})


def call_metrics(records):
    calls = [call for row in records for call in row['attempts']]
    return {'calls': len(calls), 'repairs': sum(len(row['attempts']) > 1 for row in records),
            'output_limit': sum(bool(call.get('output_limit_reached')) for call in calls),
            'input_tokens': sum(call.get('input_tokens', 0) for call in calls),
            'output_tokens': sum(call.get('output_tokens', 0) for call in calls),
            'recorded_ms': sum(call['runtime_ms'] for call in calls)}


def paired_option_review(originals, hybrids, limit=3):
    strata = defaultdict(list)
    for key, row in originals.items():
        variants = {run: edits[key]['options'] for run, edits in hybrids.items()}
        if all(opts == row['options'] for opts in variants.values()):
            continue
        warned = any(bool(edits[key]['diagnostics']['digit_sequence_changed_fields'] or
                          edits[key]['diagnostics']['relation_negation_heuristic_changes'])
                     for edits in hybrids.values())
        strata[row['gui_language'], warned].append({
            'pair_id': key, 'source_language': row['source_language'], 'gui_language': row['gui_language'],
            'question_stem': row['question_stem'], 'warning': warned,
            'original_options': row['options'], 'candidate_options': variants})
    rng = random.Random(20261128)
    return [sample for _, pool in sorted(strata.items())
            for sample in rng.sample(sorted(pool, key=lambda r: r['pair_id']), min(limit, len(pool)))]


def compare(args):
    bundle, bundle_hash = read_bundle(args.bundle)
    original = a.index(bundle['rows'], lambda r: r['pair_id'])
    inv = a.index(bundle['inventories'], lambda r: r['image_sha256'])
    report, hybrids = {}, {}
    for folder in args.runs:
        run_contract = json.loads((folder / 'contract.json').read_text(encoding='utf-8'))
        allowed = (STRICT_VALIDATOR, VALIDATOR) if args.include_strict else (VALIDATOR,)
        if run_contract['input_sha256'] != bundle_hash or run_contract['validator'] not in allowed:
            raise ValueError(f'Inputs or validator in {folder} differ from requested pilot')
        if not (folder / 'complete.json').is_file():
            raise ValueError(f'Incomplete pilot at {folder}')
        with gzip.open(folder / 'extractions.jsonl.gz', 'rt', encoding='utf-8') as stream:
            extracted = a.index(a.json_lines(stream), lambda r: r['source_key'])
        row = report[str(folder)] = {'backend': run_contract, 'extraction_calls': call_metrics(extracted.values())}
        refs = {key: extracted[source_key(r)]['referents'] for key, r in original.items()}
        if bundle['name'] == 'synthetic-extraction':
            known = stress_inputs()[2]
            row['exact_set'] = sum(sorted([s['start'], s['end']] for s in (r['referents'] or [])) ==
                                   sorted(known[key]) for key, r in extracted.items())
            row['sources'] = len(extracted)
        else:
            edits = {'S': {}, 'H': {}}
            with gzip.open(folder / 'edits.jsonl.gz', 'rt', encoding='utf-8') as stream:
                all_edits = a.index(a.json_lines(stream), lambda r: (r['pair_id'], r['scope']))
            for (pair, scope), value in all_edits.items():
                edits[scope][pair] = value
            row['metrics'] = diagnose(original, inv, refs, edits, mappings())
            row['edit_calls'] = {s: call_metrics(v.values()) for s, v in edits.items()}
            hybrids[str(folder)] = edits['H']
    out = a.output_dir(args.out)
    a.write_json(out / 'comparison.json', report)
    if hybrids:
        a.write_json(out / 'option_review_sample.json', paired_option_review(original, hybrids))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    commands = ap.add_subparsers(required=True)
    p = commands.add_parser('prepare')
    p.add_argument('--items', type=int, default=24)
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(task=prepare)
    p = commands.add_parser('edit')
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--backend', choices=('qwen', 'gemma', 'gemma-cuda', 'mock'), required=True)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--cache', type=Path)
    p.add_argument('--strict-occurrence', action='store_true')
    p.add_argument('--extraction-only', action='store_true')
    p.add_argument('--use-extractions', type=Path)
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(task=run)
    p = commands.add_parser('compare')
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--runs', type=Path, nargs='+', required=True)
    p.add_argument('--include-strict', action='store_true')
    p.add_argument('--out', type=Path, required=True)
    p.set_defaults(task=compare)
    args = ap.parse_args()
    args.task(args)


if __name__ == '__main__':
    main()
