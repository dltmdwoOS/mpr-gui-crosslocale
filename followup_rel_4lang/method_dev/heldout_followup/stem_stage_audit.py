"""Replay saved stem editors and trace the first mismatch against R_stem."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

import numpy as np

from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits

from . import archive as a
from .diagnostics import expected, mappings, norm
from .editor import source_key
from .embedding_match import accept, inventory_labels
from .embedding_study import DEFAULT as EMBEDDING, PREVIOUS, load, panels, prepare_cases
from .pilot import read_bundle
from .redesign import baseline_edits, index_edits
from .redesign_edit import locate
from .redesign_score import P1
from .repair import read_extraction

REPLAY = a.ARTIFACTS / 'redesign_gemma_replay_v1'
RETRIEVAL_K = (1, 3, 5, 10)


def plain_record(record):
    # This parser observes the previous model's response, including output its validator dropped.
    if not record:
        return {}
    try:
        data = json.loads(record[-1]['raw_output'])
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_names(row, extraction):
    return {locate(row['question_stem'], text) for text in extraction['referents']} - {None}


def lm_trace(row, record, extraction, fixed):
    offers = defaultdict(list)
    found = set()
    if fixed:
        refs = extraction['referents'] or []
        ids = {ref['span_id']: (ref['start'], ref['end']) for ref in refs}
        found.update(ids.values())
        proposals = record.get('matching_decisions')
        if not isinstance(proposals, dict):
            proposals = plain_record(record['attempts']).get('translations')
        if isinstance(proposals, dict):
            for name, replacement in proposals.items():
                if name in ids and isinstance(replacement, str):
                    offers[ids[name]].append(replacement)
    else:
        found = resolve_names(row, extraction)
        proposals = plain_record(record['calls']).get('stem_edits')
        if isinstance(proposals, list):
            for proposal in proposals:
                if isinstance(proposal, dict) and isinstance(proposal.get('replacement'), str):
                    pos = locate(row['question_stem'], proposal.get('text'))
                    if pos is not None:
                        offers[pos].append(proposal['replacement'])
    return {'found': found, 'offers': offers, 'edits': record['edits'],
            'stem': record['question_stem'], 'options': record['options'],
            'invalid_response': bool(record.get('attempts') or record.get('calls')) and (
                not isinstance(proposals, dict if fixed else list))}


def rank_names(stem, positions, labels, vectors):
    """Keep more ranks for diagnosis than the original rewriter exposes."""
    names = sorted(labels.values())
    if not names:
        return {pos: {'text': stem[slice(*pos)], 'unchanged': False, 'hits': []} for pos in sorted(positions)}
    matrix = np.stack([vectors[name] for name in names])
    ranks = {}
    for pos in sorted(positions):
        text = stem[slice(*pos)]
        scores = matrix @ vectors[text]
        order = np.argsort(-scores, kind='stable')
        ranks[pos] = {'text': text, 'unchanged': norm(text) in labels,
                      'hits': [(names[i], float(scores[i])) for i in order[:max(RETRIEVAL_K)]]}
    return ranks


def embedding_trace(row, case, ranks, policy):
    auto_ranks = {pos: rank for pos, rank in ranks.items() if pos in case['found']}
    patches, holds = accept(auto_ranks, policy)
    edits = [{'field': 'question_stem', 'start': l, 'end': r, 'text': case['stem'][l:r],
              'replacement': text, 'span_id': f'{l}:{r}'} for (l, r), text in patches.items()]
    return {'found': case['found'], 'edits': edits, 'options': row['options'],
            'stem': apply_edits(row, edits)['question_stem'],
            'ranks': ranks, 'holds': holds, 'policy': policy}


def embedding_traces(rows, inventory, refs, out):
    extraction = load(out / 'extractions.json')
    cases = prepare_cases(rows, extraction, inventory, refs)
    calibration = load(out / 'calibration.json')
    gates = {name: settings['full_fit_policy'] for name, settings in calibration['encoders'].items()}
    banks = {}
    for name in gates:
        with np.load(out / f'{name}.npz', allow_pickle=False) as cache:
            banks[name] = dict(zip(cache['texts'].tolist(), cache['matrix'], strict=True))
    for case in cases:
        row = rows[case['pair_id']]
        traces = {}
        for name, bank in banks.items():
            all_ranks = rank_names(case['stem'], case['found'] | case['required'].keys(), case['inventory'], bank)
            policies = {name: gates[name]}
            if name == 'labse' and gates[name] is not None:
                policies['labse_without_score_floor'] = (-1., gates[name][1])
            for condition, policy in policies.items():
                traces[condition] = embedding_trace(row, case, all_ranks, policy)
        yield case['pair_id'], traces


def stage_comparison(row, mapping, labels, reference_stem, trace):
    """Count the first failure, and track OCR and extraction independently as well."""
    stem = row['question_stem']
    targets = expected(row, mapping)
    required = {p: norm(t) for p, t in targets.items() if t is not None and norm(t) != norm(stem[slice(*p)])}
    exact = {p: t for p, t in targets.items() if t is not None and t != stem[slice(*p)]}
    edits = trace['edits']
    applied = {(p['start'], p['end']): p['replacement'] for p in edits}
    found = trace['found']
    if any(p['field'] != 'question_stem' for p in edits) or trace['options'] != row['options']:
        raise ValueError(f'The compared run is not stem-only at {row["pair_id"]}')
    if apply_edits(row, edits)['question_stem'] != trace['stem']:
        raise ValueError(f'Stored patches do not reproduce the saved question at {row["pair_id"]}')
    c = Counter(pairs=1, required=len(required), literal_required=len(exact), changed=trace['stem'] != stem,
                reference_changed=stem != reference_stem, exact_stem=trace['stem'] == reference_stem,
                exact_stem_when_reference_changed=stem != reference_stem and trace['stem'] == reference_stem,
                applied=len(applied), extra_at_unneeded_span=len(applied.keys() - required.keys()),
                changed_when_reference_unchanged=stem == reference_stem and trace['stem'] != stem)
    failures = []
    for pos, target in required.items():
        available = target in labels
        c['ocr_available'] += available
        c['extracted'] += pos in found
        c['extracted_and_available'] += available and pos in found
        c['extraction_partial_overlap'] += pos not in found and any(pos[0] < r and l < pos[1] for l, r in found)
        applied_match = pos in applied and norm(applied[pos]) == target
        c['correct'] += applied_match
        c['correct_outside_ocr'] += applied_match and not available
        if 'ranks' in trace and available:
            hits = [norm(text) for text, _ in trace['ranks'][pos]['hits']]
            for k in RETRIEVAL_K:
                c[f'gold_recall_at_{k}_hits'] += target in hits[:k]
                c[f'auto_recall_at_{k}_hits'] += pos in found and target in hits[:k]
        if applied_match:
            why = 'correct'
        elif pos not in found:
            why = 'source_span_missing'
        elif not available:
            why = 'target_missing_from_ocr'
        elif 'ranks' in trace:
            hits = trace['ranks'][pos]['hits']
            if not hits or norm(hits[0][0]) != target:
                why = 'target_not_ranked_first'
            else:
                hold = trace['holds'].get(pos)
                if hold is None:
                    raise ValueError(f'First-ranked reference was not applied at {row["pair_id"]}')
                why = hold
        else:
            offered = trace['offers'].get(pos, [])
            if any(norm(text) == target for text in offered):
                why = 'correct_proposal_dropped'
            elif offered:
                why = 'different_label_proposed'
            elif trace['invalid_response']:
                why = 'invalid_response'
            else:
                why = 'no_label_proposed'
        c['first_' + why] += 1
        if why != 'correct':
            failures.append({'start': pos[0], 'end': pos[1], 'source': stem[slice(*pos)], 'target': target,
                             'extracted': pos in found, 'ocr_available': available, 'stage': why,
                             'applied': applied.get(pos)})
    c['all_required_norm_correct'] += bool(required) and all(pos in applied and norm(applied[pos]) == target
                                                             for pos, target in required.items())
    if c['all_required_norm_correct'] and trace['stem'] != reference_stem:
        c['all_required_correct_but_stem_differs'] += 1
        c['all_required_correct_but_extra_edits'] += bool(applied.keys() - exact.keys())
    if sum(v for key, v in c.items() if key.startswith('first_')) != len(required):
        raise ValueError('Every required span must have exactly one outcome')
    return c, failures


def run(out):
    sets = panels(False)
    extension, _ = read_bundle(PREVIOUS / 'extension.json.gz')
    sets = {'extension': {r['pair_id']: r for r in extension['rows']}, 'evaluation': sets['evaluation']}
    union = sets['extension'] | sets['evaluation']
    references = {}
    with a.rows_from_git(a.DATA + '/conditions_6lang.jsonl.gz') as file:
        for r in file:
            if r['condition'] == 'R' and r['pair_id'] in union:
                references[r['pair_id']] = r['question_stem']
    if references.keys() != union.keys():
        raise ValueError('Missing archived R stems')
    refs, inv = mappings(), a.inventories('heldout')
    original_extraction = read_extraction('heldout')
    revised = load(P1 / 'p1_edit/repair_plan.json')['changed_sources']
    with a.rows_from_git(a.EDIT + '/rewrite_L-D-S.jsonl.gz') as file:
        original_edit = {r['pair_id']: r for r in file if r['pair_id'] in union}
    p1_edit = baseline_edits(union)
    prior = {'Qwen_D': PREVIOUS / 'extension_qwen', 'Gemma_D': PREVIOUS / 'extension_gemma'}
    d_edits = {'Qwen_D': index_edits(prior['Qwen_D'] / 'D.jsonl.gz', sets['extension']),
               'Gemma_D': index_edits(REPLAY / 'gemma_edits.jsonl.gz', sets['extension'])}
    d_extract = {name: load(path / 'extractions.json') for name, path in prior.items()}
    if any(not isinstance(r['referents'], (list, type(None))) for r in revised.values()):
        raise ValueError('Completed P1 repair plan has unresolved extractions')

    report = {'archive': a.ARCHIVE, 'panels': {}}
    with gzip.open(out / 'spans.jsonl.gz', 'wt', encoding='utf-8') as detail:
        for panel, rows in sets.items():
            counters, languages = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
            embedding = iter(embedding_traces(rows, inv, refs, EMBEDDING)) if panel == 'evaluation' else None
            for key, row in rows.items():
                src = source_key(row)
                traces = {
                    'strict': lm_trace(row, original_edit[key], original_extraction[src], fixed=True),
                    'P1_S': lm_trace(row, p1_edit[key], revised.get(src, original_extraction[src]), fixed=True),
                }
                if embedding is not None:
                    embed_key, embed_traces = next(embedding)
                    if key != embed_key:
                        raise ValueError('Embedding rows are out of order')
                    traces.update(embed_traces)
                else:
                    traces.update({name: lm_trace(row, records[key], d_extract[name][src], fixed=False)
                                   for name, records in d_edits.items()})
                labels = inventory_labels(inv[row['image_sha256']]['visible_strings'])
                for method, trace in traces.items():
                    counts, failures = stage_comparison(row, refs[row['parallel_id']], labels, references[key], trace)
                    counters[method].update(counts)
                    languages[method][row['gui_language']].update(counts)
                    if failures:
                        detail.write(json.dumps({'panel': panel, 'method': method, 'pair_id': key, 'failures': failures},
                                                ensure_ascii=False) + '\n')
            report['panels'][panel] = {'items': len({r['parallel_id'] for r in rows.values()}), 'pairs': len(rows),
                                      'all': counters, 'by_gui_language': languages,
                                      'policies': {k: v['policy'] for k, v in traces.items() if 'policy' in v}}
    a.write_json(out / 'stage_counts.json', report)
    print(out / 'stage_counts.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=a.ARTIFACTS / 'rstem_stage_audit_v1')
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(a.ROOT):
        parser.error('Use an output directory in the repository')
    run(a.output_dir(out))


if __name__ == '__main__':
    main()
