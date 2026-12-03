"""Retrieve literal OCR candidates and calibrate abstention against reference spans."""
from collections import Counter, defaultdict
from itertools import product
import random
import re

import numpy as np

from .diagnostics import norm
from .redesign_edit import same_numbers

ENCODERS = {
    'labse': {'model_id': 'sentence-transformers/LaBSE',
              'revision': '836121a0533e5664b21c7aacc5d22951f2b8b25b', 'max_length': 256,
              'pooling': 'cls_dense_tanh', 'prefix': ''},
    'e5': {'model_id': 'intfloat/multilingual-e5-base',
           'revision': 'd128750597153bb5987e10b1c3493a34e5a4502a', 'max_length': 512,
           'pooling': 'masked_mean', 'prefix': 'query: '},
}
GRID = list(product((.50, .55, .60, .65, .70, .75, .80, .85, .90, .93, .95, .97),
                    (0, .01, .02, .04, .06, .10)))
PRECISION = .9
MIN_APPLIED = 30
SEED = 20261129


def encode(texts, spec, snapshot):
    import torch
    import torch.nn.functional as functional
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
    model = AutoModel.from_pretrained(snapshot, use_safetensors=True, local_files_only=True).eval()
    dense = None
    if spec['pooling'] == 'cls_dense_tanh':
        from safetensors.torch import load_file

        weights = load_file(snapshot / '2_Dense/model.safetensors')
        dense = weights['linear.weight'], weights['linear.bias']
    vectors = []
    with torch.inference_mode():
        for start in range(0, len(texts), 32):
            batch = tokenizer([spec['prefix'] + text for text in texts[start:start + 32]],
                              padding=True, truncation=True, max_length=spec['max_length'], return_tensors='pt')
            tokens = model(**batch).last_hidden_state
            if dense is not None:
                pooled = torch.tanh(functional.linear(tokens[:, 0], *dense))
            else:
                mask = batch['attention_mask'].unsqueeze(-1)
                pooled = (tokens * mask).sum(1) / mask.sum(1)
            vectors.append(functional.normalize(pooled.float(), dim=1).numpy())
            if start % 1024 == 0 or start + 32 >= len(texts):
                print(f'Embedding {min(start + 32, len(texts))}/{len(texts)} strings', flush=True)
    return np.concatenate(vectors)


def inventory_labels(strings):
    labels = {}
    for text in sorted(strings):
        if label := norm(text):
            labels.setdefault(label, text)
    return labels


def rank(stem, positions, labels, vectors):
    candidates = sorted(labels.values())
    matrix = np.stack([vectors[s] for s in candidates]) if candidates else None
    ranked = {}
    for pos in sorted(positions):
        name = stem[slice(*pos)]
        unchanged = norm(name) in labels
        hits = []
        if candidates:
            scores = matrix @ vectors[name]
            hits = [(candidates[i], float(scores[i])) for i in np.argsort(-scores, kind='stable')[:3]]
        ranked[pos] = {'text': name, 'unchanged': unchanged, 'hits': hits}
    return ranked


def compatible(source, target):
    # Keep alphanumeric product identifiers as well as numeric sequences.
    identifiers = r'\b(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*[0-9])[A-Za-z0-9]+\b'
    return same_numbers(source, target) and re.findall(identifiers, source) == re.findall(identifiers, target)


def accept(ranked, policy):
    patches, reasons = {}, {}
    for pos, result in ranked.items():
        hits = result['hits']
        if result['unchanged']:
            reasons[pos] = 'source_name_in_inventory'
        elif not hits:
            reasons[pos] = 'no_candidates'
        elif policy is None:
            reasons[pos] = 'no_calibrated_policy'
        else:
            target, score = hits[0]
            threshold, margin = policy
            if score < threshold:
                reasons[pos] = 'low_similarity'
            elif len(hits) > 1 and (score == hits[1][1] or score - hits[1][1] < margin):
                reasons[pos] = 'ambiguous_candidate'
            elif not compatible(result['text'], target):
                reasons[pos] = 'numeric_or_identifier_change'
            else:
                patches[pos] = target
    overlaps = {p for p in patches for q in patches if p != q and p[0] < q[1] and q[0] < p[1]}
    for pos in overlaps:
        patches.pop(pos)
        reasons[pos] = 'overlapping_spans'
    return patches, reasons


def metric_counts(required, patches):
    correct = sum(required.get(pos) == norm(target) for pos, target in patches.items())
    return Counter(required=len(required), applied=len(patches), correct=correct)


def rates(counts):
    return {**counts,
            'applied_precision': counts['correct'] / counts['applied'] if counts['applied'] else None,
            'substitution_recall': counts['correct'] / counts['required'] if counts['required'] else None}


def calibrate(cases):
    """Select gates on training folds, require the precision target out of fold and on the final fit."""
    items = sorted({case['item'] for case in cases})
    random.Random(SEED).shuffle(items)
    fold_count = min(5, len(items))
    if fold_count < 2:
        raise ValueError('Calibration needs at least two independent items')
    folds = {item: i % fold_count for i, item in enumerate(items)}
    # Each policy is evaluated once per case. Fold sums then give disjoint train/validation totals.
    table = {policy: [Counter() for _ in range(fold_count)] for policy in GRID}
    for case in cases:
        fold = folds[case['item']]
        for policy, counts in table.items():
            patches, _ = accept(case['ranked'], policy)
            counts[fold].update(metric_counts(case['required'], patches))
    totals = {policy: sum(counts, Counter()) for policy, counts in table.items()}

    def choose(counts):
        valid = [p for p, c in counts.items() if c['applied'] >= MIN_APPLIED
                 and c['correct'] >= PRECISION * c['applied']]
        return max(valid, key=lambda p: (counts[p]['correct'], counts[p]['correct'] / counts[p]['applied'], *p),
                   default=None)

    validation = Counter(required=sum(len(c['required']) for c in cases), applied=0, correct=0)
    fold_policies = []
    for fold in range(fold_count):
        policy = choose({p: totals[p] - values[fold] for p, values in table.items()})
        fold_policies.append(policy)
        if policy is not None:
            validation.update({k: table[policy][fold][k] for k in ('correct', 'applied')})
    fitted = choose(totals)
    passed = fitted is not None and validation['applied'] >= MIN_APPLIED and (
        validation['correct'] >= PRECISION * validation['applied'])
    return {'selected_policy': fitted if passed else None, 'full_fit_policy': fitted,
            'out_of_fold': rates(validation), 'fold_policies': fold_policies,
            'grid': [{'policy': p, **rates(c)} for p, c in totals.items()]}


def diagnose(cases, policy):
    groups = defaultdict(Counter)
    ranked_rows = {}
    for case in cases:
        required, ranked, gold = (case[k] for k in ('required', 'ranked', 'gold_ranked'))
        patches, reasons = accept(ranked, policy)
        gold_patches, _ = accept(gold, policy)
        counts = metric_counts(required, patches)
        counts.update(rows=1, rows_edited=bool(patches), extracted=len(ranked),
                      mapped_source_spans=len(case['source_spans']),
                      extracted_source_spans=len(set(ranked) & case['source_spans']),
                      required_found=len(required.keys() & ranked.keys()), gold_span_correct=metric_counts(required, gold_patches)['correct'],
                      gold_span_applied=len(gold_patches))
        for pos, target in required.items():
            available = target in case['inventory']
            counts['ocr_available'] += available
            counts['ocr_available_and_extracted'] += available and pos in ranked
            for prefix, ranks in (('auto', ranked), ('gold', gold)):
                if available and pos in ranks:
                    hits = [norm(text) for text, _ in ranks[pos]['hits']]
                    counts[prefix + '_recall1_hits'] += target in hits[:1]
                    counts[prefix + '_recall3_hits'] += target in hits[:3]
            if pos in case['removed_ranked']:
                modified, _ = accept({pos: case['removed_ranked'][pos]}, policy)
                counts['ocr_removal_challenges'] += 1
                counts['ocr_removal_false_edits'] += bool(modified)
        counts.update('abstain_' + reason for reason in reasons.values())
        for name in ('all', 'gui_' + case['gui_language']):
            groups[name].update(counts)
        ranked_rows[case['pair_id']] = [
            {'start': p[0], 'end': p[1], **info, 'expected_normalized': required.get(p),
             'applied': patches.get(p), 'reason': reasons.get(p)} for p, info in ranked.items()
        ]
    reports = {}
    for group, counts in groups.items():
        report = rates(counts)
        denominators = {'ocr_coverage': ('ocr_available', 'required'),
                        'extraction_recall': ('required_found', 'required'),
                        'mapped_span_extraction_recall': ('extracted_source_spans', 'mapped_source_spans'),
                        'auto_recall_at_1': ('auto_recall1_hits', 'ocr_available_and_extracted'),
                        'auto_recall_at_3': ('auto_recall3_hits', 'ocr_available_and_extracted'),
                        'gold_recall_at_1': ('gold_recall1_hits', 'ocr_available'),
                        'gold_recall_at_3': ('gold_recall3_hits', 'ocr_available'),
                        'gold_span_substitution_recall': ('gold_span_correct', 'required'),
                        'ocr_removal_false_edit_rate': ('ocr_removal_false_edits', 'ocr_removal_challenges')}
        for name, (numerator, denominator) in denominators.items():
            report[name] = counts[numerator] / counts[denominator] if counts[denominator] else None
        reports[group] = report
    return reports, ranked_rows
