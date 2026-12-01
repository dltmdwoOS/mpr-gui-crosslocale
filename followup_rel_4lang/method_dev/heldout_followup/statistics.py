"""Pair-weighted effects with a semantic-item cluster bootstrap."""
from collections import defaultdict

import numpy as np


def stats(pairs, scores, contrasts):
    if not pairs:
        return {'n_items': 0, 'n_pairs': 0}
    n_cond = len(next(iter(scores.values())))
    groups = defaultdict(lambda: [0] * (n_cond + 1))
    for key, item in pairs.items():
        g = groups[item]
        for i, value in enumerate(scores[key]):
            g[i] += value
        g[-1] += 1
    table = np.array([groups[i] for i in sorted(groups)])
    sums = table.sum(0)
    rng = np.random.default_rng(20261109)
    boot = table[rng.integers(0, len(table), size=(10000, len(table)))].sum(1)
    return {'n_items': len(table), 'n_pairs': int(sums[-1]), 'correct': sums[:-1].tolist(),
            'effects_pp': {name: [round(float(value), 3) for value in (
                100 * (sums[i] - sums[j]) / sums[-1],
                *np.percentile(100 * (boot[:, i] - boot[:, j]) / boot[:, -1], [2.5, 97.5]))]
                for name, (i, j) in contrasts.items()}}
