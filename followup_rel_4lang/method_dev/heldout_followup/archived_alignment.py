"""Compare archived 6-language questions with the exact R_stem/R controls."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from . import archive as a
from .analyze import CORE_FIELDS, REL4_BUNDLE_SHA, joined_scores, outcome
from .diagnostics import expected, mappings
from .redesign import baseline_edits
from .redesign_score import P1, render
from .statistics import stats
from .stem_stage_audit import lm_trace, stage_comparison
from .embedding_match import inventory_labels

MAIN_REFERENCE = a.FIXED + '/package/solve_addon_L/followup_rel_6lang/method6/source/rstem6_conditions.jsonl.gz'
HELDOUT_REFERENCE = a.BASE + '/expA_translation_heldout_20261125/work/OR_gemma_conditions.jsonl.gz'
SELF_EDITORS = ('qwen3_vl_8b', 'qwen3_vl_4b', 'uitars_15_7b', 'internvl35_8b')


def archive_index(path, key):
    with a.rows_from_git(path) as rows:
        return a.index(rows, key)


def reference_rows(originals, split):
    path = MAIN_REFERENCE if split == 'main' else HELDOUT_REFERENCE
    archive = archive_index(path, lambda r: (r['pair_id'], r['condition']))
    result = {}
    for key, row in originals.items():
        o, r = (archive[key, c] for c in ('O', 'R'))
        if o['question_stem'] != row['question_stem'] or o['options'] != row['options']:
            raise ValueError(f'Original differs in {path}: {key}')
        stem = render(r['question_stem'], o['options'])
        if split == 'main':
            archived = archive[key, 'R_stem']
            if archived['question'] != stem or archived['options'] != o['options']:
                raise ValueError(f'Archived R_stem does not reconstruct at {key}')
            if o['image_sha256'] != row['image_sha256']:
                raise ValueError(f'Image checksum mismatch at {key}')
        if o['gold_answer'] != r['gold_answer'] or o['parallel_id'] != row['parallel_id']:
            raise ValueError(f'Incompatible reference row at {key}')
        result[key] = {'O': render(o['question_stem'], o['options']), 'R': render(r['question_stem'], r['options']),
                       'R_stem': stem, 'stem': r['question_stem'], 'options': r['options'],
                       'gold': o['gold_answer']}
    if {key for key, _ in archive} != set(originals):
        raise ValueError('Reference coverage differs from original pair set')
    return result


def count_match(original, ref, question):
    a_marker = ' A: '
    if question.count(a_marker) != 1:
        raise ValueError(f'Cannot uniquely identify the stem at {original["pair_id"]}')
    stem, options = question.split(a_marker, 1)
    ref_needed = ref['O'] != ref['R_stem']
    first_options = render('', original['options']).removeprefix(a_marker)
    target_options = render('', ref['options']).removeprefix(a_marker)
    return Counter(pairs=1, reference_stem_changed=ref_needed, reference_full_changed=ref['O'] != ref['R'],
                   rstem_exact=question == ref['R_stem'], rstem_exact_where_changed=ref_needed and question == ref['R_stem'],
                   stem_exact=stem == ref['stem'], stem_exact_where_changed=ref_needed and stem == ref['stem'],
                   stem_changed=stem != original['question_stem'], r_exact=question == ref['R'],
                   r_exact_where_changed=ref['O'] != ref['R'] and question == ref['R'],
                   options_exact_R=options == target_options, options_changed=options != first_options)


def predicted_questions(path, originals, refs):
    contract = a.git_json(path + '/run_contract.json')
    raw = archive_index(path + '/predictions.jsonl.gz', lambda r: (r['pair_id'], r['condition']))
    if raw.keys() != {(p, c) for p in originals for c in ('M_S', 'M_H')}:
        raise ValueError(f'Unexpected prediction rows at {path}')
    for (p, _), row in raw.items():
        if (row['experiment_fingerprint'] != contract['experiment_fingerprint']
                or row['parallel_id'] != originals[p]['parallel_id']
                or row['query_language'] != originals[p]['source_language']
                or row['gui_language'] != originals[p]['gui_language']
                or row['gold_answer'] != refs[p]['gold']
                or outcome(row) != bool(row['correct'])):
            raise ValueError(f'Invalid prediction alignment at {path}, {p}')
    return contract, raw


def main_texts(originals, refs):
    result = {}
    for editor, model_names in (('fixed_L', ('qwen3_vl_8b',)), ('self_V', SELF_EDITORS)):
        result[editor] = {}
        for model in model_names:
            if editor == 'fixed_L':
                path = a.FIXED + f'/results/unpacked/{model}/followup_rel_6lang/results/method6L_{model}/full'
            else:
                path = (a.BASE + f'/method_6lang_20261119/results/full_{model}/unpacked/'
                        f'followup_rel_6lang/results/method6_{model}/full')
            _, predictions = predicted_questions(path, originals, refs)
            counts = {s: Counter() for s in ('S', 'H')}
            for (key, cell), pred in predictions.items():
                counts[cell[-1]].update(count_match(originals[key], refs[key], pred['question']))
            result[editor][model] = counts
    return result


def heldout_texts(originals, refs):
    edits = {s: archive_index(a.EDIT + f'/rewrite_L-D-{s}.jsonl.gz', lambda r: r['pair_id']) for s in ('S', 'H')}
    edits['P1_S'] = baseline_edits(originals)
    mapping, inventory = mappings(), a.inventories('heldout')
    counters = {s: Counter() for s in edits}
    stages = {s: Counter() for s in ('S', 'H')}
    groups = {name: set() for name in ('same_stem_options_changed', 'same_exact_input', 'correct_changed_S',
                                      'changed_other_S', 'unchanged_S_when_Rstem_changed',
                                      'correct_same_stem_options_changed')}
    for key, row in originals.items():
        ref = refs[key]
        if edits['S'][key]['extracted_referents'] != edits['H'][key]['extracted_referents']:
            raise ValueError(f'S and H extract differently at {key}')
        for scope, result in edits.items():
            edited = result[key]
            for k in ('image_sha256', 'image_path', 'parallel_id', 'source_language', 'gui_language'):
                if edited[k] != row[k]:
                    raise ValueError(f'Incompatible edit input {key}: {k}')
            text = render(edited['question_stem'], edited['options'])
            if 'modified_question' in edited and text != edited['modified_question']:
                raise ValueError(f'Edited question did not reproduce at {key}')
            counters[scope].update(count_match(row, ref, text))
            if scope in stages:
                # Measure only the stem edits here. Option fidelity is measured directly above.
                trace = lm_trace(row, edited, {'referents': edited['extracted_referents']}, fixed=True)
                trace['options'] = row['options']
                labels = inventory_labels(inventory[row['image_sha256']]['visible_strings'])
                c, _ = stage_comparison(row, mapping[row['parallel_id']], labels, ref['stem'], trace)
                stages[scope].update(c)
        s, h = (edits[c][key] for c in ('S', 'H'))
        old = row['question_stem']
        if s['question_stem'] == h['question_stem']:
            groups['same_exact_input' if s['options'] == h['options'] else 'same_stem_options_changed'].add(key)
        if ref['stem'] != old:
            if s['question_stem'] == ref['stem']:
                groups['correct_changed_S'].add(key)
            elif s['question_stem'] != old:
                groups['changed_other_S'].add(key)
            else:
                groups['unchanged_S_when_Rstem_changed'].add(key)
            if s['question_stem'] == h['question_stem'] == ref['stem'] and h['options'] != row['options']:
                groups['correct_same_stem_options_changed'].add(key)
    return counters, stages, edits, groups


def heldout_effects(originals, refs, edits, subsets):
    results = {}
    for model in a.SOLVERS:
        l_contract, l = predicted_questions(a.held_path(model, 'L'), originals, refs)
        ot_contract, ot = predicted_questions(a.held_path(model, 'OT'), originals, refs)
        if any(l_contract[k] != ot_contract[k] for k in (*CORE_FIELDS, 'queue_order', 'code_sha256')):
            raise ValueError(f'Solver contracts differ for {model}')
        scores = {}
        for key, ref in refs.items():
            o, s, h = ot[key, 'M_S'], l[key, 'M_S'], l[key, 'M_H']
            for saved, desired in ((o, ref['O']), (s, render(edits['S'][key]['question_stem'], edits['S'][key]['options'])),
                                   (h, render(edits['H'][key]['question_stem'], edits['H'][key]['options']))):
                if saved['question'] != desired:
                    raise ValueError(f'Archived solver input differs at {key}')
            scores[key] = [outcome(r) for r in (o, s, h)]
        contrasts = {'S_minus_O': (1, 0), 'H_minus_O': (2, 0), 'H_minus_S': (2, 1)}
        results[model] = {}
        for name, keys in subsets.items():
            items = {k: originals[k]['parallel_id'] for k in keys}
            results[model][name] = stats(items, {k: scores[k] for k in keys}, contrasts)
    return results


def historical_stem_effect(originals, refs, subsets):
    model = 'qwen3_vl_8b'
    path = a.held_path(model, 'OT')
    contract, ot = predicted_questions(path, originals, refs)
    _, l = predicted_questions(a.held_path(model, 'L'), originals, refs)
    official = {'O': {p: ot[p, 'M_S'] for p in originals}, 'H': {p: l[p, 'M_H'] for p in originals}}
    manifest = a.git('show', f'{a.ARCHIVE}:{a.REL6_BUNDLE}')
    hashes = {x['path']: x['sha256'] for x in json.loads(manifest)['images']}
    older = (a.ROOT / 'followup_rel_4lang/bundle_manifest.json').read_bytes()
    if hashlib.sha256(older).hexdigest() != REL4_BUNDLE_SHA:
        raise ValueError('Historical 4-language image manifest differs')
    images = {hashlib.sha256(manifest).hexdigest(): hashes,
              REL4_BUNDLE_SHA: {x['path']: x['sha256'] for x in json.loads(older)['images']}}
    source_sha = a.git_json(a.PREP + '/heldout_inputs_report.json')['source']['conditions_6lang']
    scores, evidence = joined_scores(model, originals, {p: {'gold_answer': r['gold']} for p, r in refs.items()},
                                     official, contract, images, source_sha,
                                     {p: {'question': r['R']} for p, r in refs.items()}, None)
    exact_stem_only = {p for p in scores if refs[p]['R'] == refs[p]['R_stem'] != refs[p]['O']}
    groups = {'R_is_Rstem': exact_stem_only,
              'S_left_original': exact_stem_only & subsets['unchanged_S_when_Rstem_changed'],
              'S_did_not_reproduce_Rstem': exact_stem_only - subsets['correct_changed_S']}
    return {'model': model, 'joined_pairs': len(scores), 'evidence': evidence,
            'results': {name: stats({p: originals[p]['parallel_id'] for p in keys}, {p: scores[p] for p in keys},
                                    {'Rstem_minus_O_within_REL': (1, 0)}) for name, keys in groups.items()}}


def reference_counts(originals, mappings):
    counts = Counter()
    for row in originals.values():
        stem = row['question_stem']
        changes = expected(row, mappings[row['parallel_id']])
        n = sum(t is not None and t != stem[slice(*pos)] for pos, t in changes.items())
        counts[n] += 1
    return counts


def run(out):
    main = a.inputs('main')
    heldout = a.inputs('heldout')
    main_ref = reference_rows(main, 'main')
    held_ref = reference_rows(heldout, 'heldout')
    counts, stages, edits, subsets = heldout_texts(heldout, held_ref)
    main_results = main_texts(main, main_ref)
    outcomes = heldout_effects(heldout, held_ref, edits, subsets)
    refs = mappings()
    report = {'archive': a.ARCHIVE, 'main': main_results, 'heldout': counts, 'heldout_stage_counts': stages,
              'reference_changes_per_pair': {k: reference_counts(rows, refs)
                                             for k, rows in (('main', main), ('heldout', heldout))},
              'heldout_solver_columns': ['O', 'S', 'H'], 'heldout_solver_by_edit': outcomes,
              'heldout_historical_R_as_Rstem': historical_stem_effect(heldout, held_ref, subsets)}
    a.write_json(out / 'summary.json', report)
    print(out / 'summary.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=a.ARTIFACTS / 'archive_alignment_v1')
    args = parser.parse_args()
    path = args.out.resolve()
    if not path.is_relative_to(a.ROOT):
        parser.error('Use an output directory in the repository')
    run(a.output_dir(path))


if __name__ == '__main__':
    main()
