"""P0. Recompute held-out effects and historical R gaps on verified common pairs."""
import argparse
from collections import Counter
import hashlib
import json

from . import archive as a
from .diagnostics import diagnose, mappings, review_sample
from .statistics import stats
from mpr_crosslocale.methods.selective_alignment.schemas import fields, render

MODEL_PATHS = {
    'qwen3_vl_8b': ('20261116/qwen3_8b_frja_full/unpacked', 'rel6new_qwen3_vl_8b'),
    'qwen3_vl_4b': ('20261117/qwen3_vl_4b_6lang/unpacked_01_rel', 'rel6new_qwen3_vl_4b'),
    'uitars_15_7b': ('20261116/uitars_expA6/unpacked', 'rel6new_uitars_15_7b'),
    'internvl35_8b': ('20261116/internvl35_rel6new/unpacked', 'rel6new_internvl35_8b'),
    'internvl35_4b': ('20261117/internvl35_4b_6lang/unpacked_01_rel', 'rel6new_internvl35_4b'),
    'minicpm_v45': ('20261117/minicpm_6lang_rel/unpacked', 'rel6new_minicpm_v45'),
}
REL6_BUNDLE = a.REL6_BUNDLE
REL4_SHA = 'e5aa6cd0c426cc648322c8c7702b1b6985fddb09ad895d70a85d86c6a3de38ce'
REL4_BUNDLE_SHA = 'b66ece0b609571a8a387a6f3a94c23b428d40f8c55a245b567086bf3c0463757'
CORE_FIELDS = ('model_config', 'system_prompt', 'prompt_template_version', 'score_labels',
               'batch_size', 'strict_batch_size')
PACKAGE_ROOT = a.ROOT / 'followup_rel_4lang/artifacts/new_models_expA_20261115/packages'


def sources(model, internvl35_rel4=None):
    if model == 'internvl25_8b':
        yield 'git', (a.BASE + '/model_results_20261116/internvl25_rel6/unpacked/rel6_internvl25_8b/full', a.ARCHIVE)
        return
    folder, run = MODEL_PATHS[model]
    yield 'git', (a.BASE + f'/model_results_{folder}/followup_rel_6lang/results/{run}/full', a.ARCHIVE)
    if model == 'qwen3_vl_8b':
        yield 'git', ('followup_rel_4lang/artifacts/qwen3_single4090_20261107/full_rel', '533633c')
    elif model == 'minicpm_v45':
        yield 'git', (a.BASE + '/model_results_20261116/minicpm/unpacked/minicpm_rel/full', a.ARCHIVE)
    elif model == 'internvl35_8b' and internvl35_rel4 is not None:
        yield 'local', internvl35_rel4
    elif model in ('qwen3_vl_4b', 'uitars_15_7b', 'internvl35_4b'):
        package = next((PACKAGE_ROOT / model).glob('sizes_*.tar.gz'))
        yield 'tar', (package, f'sizes_{model}/rel_full')


def rel_rows(kind, paths, originals):
    if kind == 'git':
        path, ref = paths
        contract = a.git_json(path + '/run_contract.json', ref)
        with a.rows_from_git(path + '/results.jsonl.gz', ref) as rows:
            data = select_rel(rows, originals)
        origin = f'{ref}:{path}'
    elif kind == 'local':
        contract = json.loads((paths / 'run_contract.json').read_text(encoding='utf-8'))
        results = paths / 'results.jsonl.gz'
        if not results.exists():
            results = paths / 'results.jsonl'
        with a.local_rows(results) as stream:
            data = select_rel(a.json_lines(stream), originals)
        origin = str(paths)
    else:
        package, prefix = paths
        # The existing tar contains JSONL files. Reading a member never extracts it.
        import tarfile
        with tarfile.open(package, 'r:gz') as tar:
            with tar.extractfile(prefix + '/run_contract.json') as stream:
                contract = json.load(stream)
            with tar.extractfile(prefix + '/results.jsonl') as stream:
                data = select_rel(a.json_lines(stream), originals)
        origin = str(package.relative_to(a.ROOT)) + ':' + prefix
    return origin, contract, data


def select_rel(rows, originals):
    keys = ('pair_id', 'condition', 'image_path', 'gold_answer', 'question', 'status',
            'parsed_generated_label', 'parse_success', 'correct', 'rendered_prompt', 'hardware',
            'experiment_fingerprint')
    return a.index(({k: row[k] for k in keys} for row in rows
                    if row['condition'] in ('O', 'R') and row['pair_id'] in originals),
                   lambda row: (row['pair_id'], row['condition']))


def outcome(row):
    return int(row['status'] == 'success' and row['parse_success'] and
               row['parsed_generated_label'] == row['gold_answer'])


def joined_scores(model, originals, labels, official, held_contract, images, locked_dataset, frozen_r, internvl35_rel4):
    joined, evidence = {}, []
    for kind, path in sources(model, internvl35_rel4):
        origin, contract, rows = rel_rows(kind, path, originals)
        dataset = contract['dataset_sha256']
        if dataset not in (REL4_SHA, locked_dataset):
            raise ValueError(f'Unknown historical dataset lock in {origin}')
        image_lock = contract['bundle_manifest_sha256']
        image_index = images.get(image_lock)
        differences = {k: [contract.get(k), held_contract.get(k)] for k in CORE_FIELDS
                       if contract.get(k) != held_contract.get(k)}
        same_code = sorted(k for k, v in contract['code_sha256'].items()
                           if held_contract['code_sha256'].get(k) == v)
        shared_code = set(contract['code_sha256']) & set(held_contract['code_sha256'])
        different_code = sorted(shared_code - set(same_code))
        rejected = Counter()
        agreements = Counter()
        compatible = 0
        for (pair_id, condition), old in rows.items():
            if condition != 'O' or (pair_id, 'R') not in rows:
                continue
            row = originals[pair_id]
            r = rows[pair_id, 'R']
            h0 = official['O'][pair_id]
            old_path = row['image_path'].split('/', 1)[1]
            if any(r0['experiment_fingerprint'] != contract['experiment_fingerprint'] for r0 in (old, r)):
                raise ValueError(f'Fingerprint mismatch in {origin} {pair_id}')
            if r['question'] != frozen_r[pair_id]['question']:
                rejected['R_question_differs'] += 1
                continue
            if old['question'] != h0['question']:
                rejected['O_question_differs'] += 1
                continue
            if old['image_path'] != old_path or r['image_path'] != old_path:
                rejected['image_path_differs'] += 1
                continue
            if image_index is None or image_index.get(old_path) != row['image_sha256']:
                rejected['unverified_image_sha'] += 1
                continue
            gold = labels[pair_id]['gold_answer']
            if old['gold_answer'] != gold or r['gold_answer'] != gold:
                rejected['gold_differs'] += 1
                continue
            if any(outcome(r0) != bool(r0['correct']) for r0 in (old, r)):
                raise ValueError(f'Historical answer/score mismatch in {origin} {pair_id}')
            if pair_id in joined:
                raise ValueError(f'Overlapping historical sources for {model}: {pair_id}')
            joined[pair_id] = (outcome(old), outcome(r), outcome(h0), outcome(official['H'][pair_id]))
            compatible += 1
            agreements['O_label'] += old['parsed_generated_label'] == h0['parsed_generated_label']
            agreements['O_correct'] += outcome(old) == outcome(h0)
            agreements['O_rendered_prompt'] += old['rendered_prompt'] == h0['rendered_prompt']
            agreements['O_hardware_record'] += old['hardware'] == h0['hardware']
        evidence.append({'origin': origin, 'dataset_sha256': dataset, 'image_manifest_sha256': image_lock,
                         'matched_pairs': compatible, 'rejected': rejected, 'agreements': agreements,
                         'contract_differences': differences, 'shared_code_hash_matches': same_code,
                         'shared_code_hash_differences': different_code,
                         'software_versions_equal': contract['software_versions'] == held_contract['software_versions'],
                         'legacy_batching_policy': contract['batching_policy'],
                         'heldout_queue_order': held_contract['queue_order']})
    return joined, evidence


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=a.Path, default=a.ARTIFACTS / 'heldout_followup_p0')
    ap.add_argument('--internvl35-rel4', type=a.Path, help='Directory of the original InternVL3.5-8B 4-language REL results and contract')
    args = ap.parse_args()
    out = a.output_dir(args.out)
    originals = a.inputs('heldout')
    inv = a.inventories('heldout')
    ref = mappings()
    with a.rows_from_git(a.PREP + '/heldout_labels_PRIVATE.jsonl') as rows:
        labels = a.index(rows, lambda r: r['pair_id'])
    held_source = a.git_json(a.PREP + '/heldout_inputs_report.json')['source']['conditions_6lang']
    manifest_raw = a.git('show', f'{a.ARCHIVE}:{REL6_BUNDLE}')
    manifest = {r['path']: r['sha256'] for r in json.loads(manifest_raw)['images']}
    images = {hashlib.sha256(manifest_raw).hexdigest(): manifest}
    # Original four-language runs require their own byte-verified image manifest.
    legacy = a.ROOT / 'followup_rel_4lang/bundle_manifest.json'
    if legacy.exists() and hashlib.sha256(legacy.read_bytes()).hexdigest() == REL4_BUNDLE_SHA:
        images[REL4_BUNDLE_SHA] = {r['path']: r['sha256'] for r in json.loads(legacy.read_bytes())['images']}
    with a.rows_from_git(a.BASE + '/expA_translation_heldout_20261125/work/OR_gemma_conditions.jsonl.gz') as rows:
        frozen_r = a.index((r for r in rows if r['condition'] == 'R'), lambda r: r['pair_id'])
    if frozen_r.keys() != originals.keys():
        raise ValueError('Frozen R inputs have different pair coverage')
    edits = {}
    for name in ('S', 'H'):
        with a.rows_from_git(a.EDIT + f'/rewrite_L-D-{name}.jsonl.gz') as rows:
            edits[name] = a.index(rows, lambda r: r['pair_id'])
    refs = {key: row['extracted_referents'] for key, row in edits['H'].items()}
    diagnostic = diagnose(originals, inv, refs, edits, ref)
    a.write_json(out / 'diagnostics.json', diagnostic)
    if any(row['extracted_referents'] != refs[key] for key, row in edits['S'].items()):
        raise ValueError('Archived S and H source extractions differ')
    a.write_json(out / 'option_review_sample.json', review_sample(originals, edits['H']))
    tpath = a.PREP + '/package/solve_addon_H/followup_rel_6lang/method6/source/heldout_T.jsonl.gz'
    with a.rows_from_git(tpath) as rows:
        texts = {'O': originals, 'T': a.index(rows, lambda r: r['pair_id']), **edits}
    audit_path = a.ROOT / 'followup_rel_4lang/artifacts/new_models_expA_20261115/translation/work/mapping_audit_bad_refs_all366.json'
    bad = set(json.loads(audit_path.read_text(encoding='utf-8')))
    subsets = {'all': lambda k: True,
               'old_4_directions': lambda k: not {'fr', 'ja'} & set(k.split('::')[-2:]),
               'fr_ja_directions': lambda k: bool({'fr', 'ja'} & set(k.split('::')[-2:])),
               'dependent': lambda k: labels[k]['text_dependency'] == 'dependent',
               'independent': lambda k: labels[k]['text_dependency'] == 'independent',
               'noncandidate': lambda k: labels[k]['heldout_group'] == 'noncandidate',
               'exclude_flagged': lambda k: not labels[k]['source_issue'] and originals[k]['parallel_id'] not in bad,
               'extract_failed': lambda k: refs[k] is None,
               'extract_succeeded': lambda k: refs[k] is not None,
               'same_stem_S_H': lambda k: edits['S'][k]['question_stem'] == edits['H'][k]['question_stem'],
               'same_stem_S_H_extract_succeeded': lambda k: refs[k] is not None and edits['S'][k]['question_stem'] == edits['H'][k]['question_stem']}
    for lg in ('en', 'zh', 'th', 'ru', 'fr', 'ja'):
        subsets['gui_' + lg] = lambda k, lg=lg: originals[k]['gui_language'] == lg
    report = {'archive': a.ARCHIVE, 'bootstrap': {'draws': 10000, 'seed': 20261109, 'cluster': 'parallel_id'}, 'historical_columns': ['O_rel', 'R_rel', 'O_held', 'H_held'],
              'heldout_columns': ['O', 'T', 'S', 'H'], 'models': {}}
    for model in a.SOLVERS:
        official, contracts = {}, {}
        for arm, conditions in [('OT', ('O', 'T')), ('L', ('S', 'H'))]:
            path = a.held_path(model, arm)
            contracts[arm] = a.git_json(path + '/run_contract.json')
            with a.rows_from_git(path + '/predictions.jsonl.gz') as rows:
                predictions = a.index(rows, lambda r: (r['pair_id'], r['condition']))
            if len(predictions) != 2 * len(originals):
                raise ValueError(f'Held-out queue has an unexpected number of rows for {model}, {arm}')
            for code, condition in zip(('M_S', 'M_H'), conditions):
                official[condition] = {key: predictions[key, code] for key in originals}
                for key, row in official[condition].items():
                    if (row['gold_answer'] != labels[key]['gold_answer'] or
                            row['question'] != render(fields(texts[condition][key])) or
                            row['experiment_fingerprint'] != contracts[arm]['experiment_fingerprint'] or
                            outcome(row) != bool(row['correct'])):
                        raise ValueError(f'Held-out prediction mismatch {model} {condition} {key}')
        if any(contracts['OT'][k] != contracts['L'][k] for k in (*CORE_FIELDS, 'queue_order', 'code_sha256')):
            raise ValueError(f'Held-out arm contracts differ for {model}')
        joined, evidence = joined_scores(model, originals, labels, official, contracts['OT'], images, held_source,
                                         frozen_r, args.internvl35_rel4)
        full = {k: tuple(outcome(official[c][k]) for c in ('O', 'T', 'S', 'H')) for k in originals}
        row = report['models'][model] = {'historical_sources': evidence, 'historical': {}, 'heldout': {}}
        for tag, predicate in subsets.items():
            common = {k: originals[k]['parallel_id'] for k in joined if predicate(k)}
            keys = {k: r['parallel_id'] for k, r in originals.items() if predicate(k)}
            row['historical'][tag] = stats(common, joined, {
                'R_minus_O_within_REL': (1, 0), 'H_minus_O_within_heldout': (3, 2),
                'R_minus_H_cross_run_descriptive': (1, 3), 'O_REL_minus_O_heldout': (0, 2)})
            row['heldout'][tag] = stats(keys, full, {'H_minus_O': (3, 0), 'H_minus_T': (3, 1), 'H_minus_S': (3, 2)})
        print(model, row['historical']['all'], flush=True)
    a.write_json(out / 'oracle_gap.json', report)


if __name__ == '__main__':
    main()
