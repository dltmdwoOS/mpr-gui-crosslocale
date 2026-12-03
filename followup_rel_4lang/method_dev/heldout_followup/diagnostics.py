"""Use frozen reference mappings only after editing, as diagnostic proxies."""
from collections import Counter, defaultdict
import random

from followup_rel_4lang.method_dev.two_stage_v2.legacy import canonicalize_visible_strings
from .archive import DATA, index, rows_from_git


def mappings():
    with rows_from_git(DATA + '/reference_mappings.jsonl') as rows:
        return index(rows, lambda row: row['parallel_id'])


def norm(text):
    return next(iter(canonicalize_visible_strings([text])), '')


def span_key(span):
    return span['start'], span['end']


def stem_spans(mapping, language):
    return mapping['spans'][language]['question_stem']


def expected(row, mapping):
    source = stem_spans(mapping, row['source_language'])
    target = {s['ref_id']: s['text'] for s in stem_spans(mapping, row['gui_language'])}
    if any(row['question_stem'][s['start']:s['end']] != s['text'] for s in source):
        raise ValueError(f"Reference offsets do not match {row['pair_id']}")
    return {span_key(s): target.get(s['ref_id']) for s in source}


def coverage(text, strings):
    if text in strings:
        return 'exact'
    clean = norm(text)
    if clean in strings:
        return 'normalized'
    if len(clean) >= 3 and any(len(s) >= 3 and (clean in s or s in clean) for s in strings):
        return 'partial'
    return 'absent'


def diagnose(originals, inventories, refs, edits, reference):
    sources, ocr, cells = {}, defaultdict(Counter), defaultdict(Counter)
    for pair_id, row in originals.items():
        mapping = reference[row['parallel_id']]
        targets = expected(row, mapping)
        pred = refs[pair_id]
        key = row['source_language'], row['question_stem']
        entry = (pred, set(targets))
        if sources.setdefault(key, entry) != entry:
            raise ValueError('The same source has inconsistent extracted or reference spans')
        inv = inventories[row['image_sha256']]
        if inv['gui_language'] != row['gui_language']:
            raise ValueError(f'Inventory language mismatch for {pair_id}')
        strings = set(inv['visible_strings'])
        found = {k: coverage(v, strings) if v is not None else 'unmapped' for k, v in targets.items()}
        for g in ('all', row['gui_language'], f'referents_{len(targets)}'):
            c = ocr[g]
            c['pairs'] += 1
            c.update(found.values())
            if found:
                c['pairs_with_reference'] += 1
                c['pairs_all_exact_or_normalized'] += all(v in ('exact', 'normalized') for v in found.values())
        for scope, results in edits.items():
            edit = results[pair_id]
            c = cells[scope]
            c['pairs'] += 1
            c['stem_changed'] += row['question_stem'] != edit['question_stem']
            c['options_changed'] += row['options'] != edit['options']
            c['status_' + edit['status']] += 1
            c['stem_' + edit['component_status']['stem']] += 1
            c['options_' + edit['component_status']['options']] += 1
            c['repair_calls'] += max(0, len(edit['attempts']) - 1)
            c['digit_warning_pairs'] += bool(edit['diagnostics']['digit_sequence_changed_fields'])
            c['relation_warning_pairs'] += bool(edit['diagnostics']['relation_negation_heuristic_changes'])
            for span in pred or []:
                position = span_key(span)
                decisions = edit['matching_decisions'] or {}
                available = found.get(position, 'unmapped') in ('exact', 'normalized')
                c['supplied'] += 1
                c['supplied_reference_available'] += available
                if span['span_id'] not in decisions:
                    c['unresolved'] += 1
                    continue
                value = decisions[span['span_id']]
                if value is None:
                    c['explicit_null'] += 1
                    c['null_when_reference_available'] += available
                    c['null_when_mapped_reference_unavailable'] += found.get(position) in ('absent', 'partial')
                else:
                    c['selected'] += 1
                    c['selected_mapping_mismatch_when_available'] += available and value != norm(targets[position])
                    correct = position in targets and targets[position] is not None and value == norm(targets[position])
                    c['selected_mapping_match'] += correct
                    c['selected_mapping_match_when_available'] += correct and available
                    c['applied_mapping_match'] += correct and value != span['text']
            c['applied'] += len(edit['edits'])
            applied = {span_key(x): x['replacement'] for x in edit['edits']}
            c['required_mapped'] += len(targets) - sum(v is None for v in targets.values())
            c['wrong_substitution_proxy'] += len(edit['edits']) - sum(
                position in targets and targets[position] is not None and text == norm(targets[position])
                for position, text in applied.items())
            for position, target in targets.items():
                if target is not None:
                    start, end = position
                    before = row['question_stem'][start:end]
                    unchanged = not any(left < end and start < right for left, right in applied)
                    c['aligned_required'] += (norm(applied[position]) == norm(target) if position in applied
                                              else unchanged and norm(before) == norm(target))
    extraction = defaultdict(Counter)
    for (language, _), (pred, gold) in sources.items():
        positions = {span_key(span) for span in pred or []}
        for group in ('all', language, f'referents_{len(gold)}'):
            c = extraction[group]
            c['sources'] += 1
            c['failed'] += pred is None
            c['reference_spans'] += len(gold)
            c['predicted_spans'] += len(positions)
            c['matched_spans'] += len(positions & gold)
            c['all_references_extracted'] += pred is not None and gold <= positions
            c['exact_set'] += pred is not None and gold == positions
    def ratio(n, d):
        return round(n / d, 6) if d else None

    return {
        'extraction': {
            key: {**c, 'precision': ratio(c['matched_spans'], c['predicted_spans']),
                  'recall': ratio(c['matched_spans'], c['reference_spans']),
                  'f1': ratio(2 * c['matched_spans'], c['predicted_spans'] + c['reference_spans'])}
            for key, c in extraction.items()
        },
        'ocr': {
            key: {**c, 'coverage_exact_or_normalized': ratio(c['exact'] + c['normalized'],
                                                            sum(c[k] for k in ('exact', 'normalized', 'partial', 'absent'))),
                  'all_reference_coverage': ratio(c['pairs_all_exact_or_normalized'], c['pairs_with_reference'])}
            for key, c in ocr.items()
        },
        'editing': {
            key: {**c, 'applied_mapping_precision': ratio(c['applied_mapping_match'], c['applied']),
                  'alignment_recall': ratio(c['aligned_required'], c['required_mapped']),
                  'matching_accuracy_when_available': ratio(c['selected_mapping_match_when_available'],
                                                            c['supplied_reference_available'])}
            for key, c in cells.items()
        }
    }


def review_sample(originals, hybrid, limit=3):
    """Balance each GUI language across those with and without automatic warnings."""
    groups = defaultdict(list)
    for key, edit in hybrid.items():
        row = originals[key]
        if edit['options'] != row['options']:
            flags = edit['diagnostics']
            warned = bool(flags['digit_sequence_changed_fields'] or flags['relation_negation_heuristic_changes'])
            groups[row['gui_language'], warned].append(key)
    rng = random.Random(20261128)
    return [
        {'pair_id': key, 'gui_language': language, 'warning': warned,
         'original_options': originals[key]['options'], 'edited_options': hybrid[key]['options']}
        for (language, warned), keys in sorted(groups.items())
        for key in rng.sample(sorted(keys), min(limit, len(keys)))
    ]
