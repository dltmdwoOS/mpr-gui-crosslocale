"""Training-free OCR ranking. No dependency on reference answers or parallel questions."""

from dataclasses import dataclass
import numpy as np
from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits
from ..stem_only import worker as w


@dataclass(frozen=True)
class Ranking:
    winner: str
    confidence: float


def best(labels, scores):
    scores = np.asarray(scores, dtype=np.float64)
    if scores.shape != (len(labels),) or not np.isfinite(scores).all() or not labels:
        raise ValueError("Invalid scores")
    i = int(scores.argmax())
    gap = float(scores[i] - np.partition(scores, -2)[-2]) if len(scores) > 1 else float("inf")
    return Ranking(labels[i], gap)


def relative(labels, scores):
    """One minus the ratio of squared nearest and runner-up distances for unit vectors."""
    result = best(labels, scores)
    if len(labels) == 1:
        return result
    runner = float(np.partition(scores, -2)[-2])
    return Ranking(result.winner, result.confidence / max(1 - runner, 1e-7))


def ranks(x):
    # Average tied ranks so lexicographic ordering does not manufacture consensus.
    _, inverse, counts = np.unique(-np.asarray(x), return_inverse=True, return_counts=True)
    return (counts.cumsum() - (counts - 1) / 2)[inverse]


def fusion(labels, *scores):
    return best(labels, sum(1 / (60 + ranks(x)) for x in scores))


def neighborhood(labels, scores, candidates, anchors, k=4):
    """Difference and ratio margins. Anchors are same-language development names only."""
    if len(anchors) < k or len(labels) < 2:
        return best(labels, scores), best(labels, scores)
    reverse = candidates @ anchors.T
    neighborhood_mean = np.partition(reverse, -k, axis=1)[:, -k:].mean(1)
    forward = np.sort(scores)[-k:].mean()
    avg = (forward + neighborhood_mean) / 2
    diff = best(labels, scores - avg)
    # Nonpositive local similarity makes the ratio ill-defined.
    return diff, best(labels, scores / avg if (avg > 0).all() else scores)


def valid(name, target):
    return all(rx.findall(name) == rx.findall(target) for rx in (w.NUMBER, w.IDENTIFIER))


def choose(stem, names, inventory, predict):
    """Map unique source offsets to ranked proposals, retaining V1's skip rules."""
    proposals = {}
    for pos in sorted({w.locate(stem, n) for n in names} - {None}):
        name = stem[slice(*pos)]
        if inventory and w.norm(name) not in inventory:
            proposals[pos] = predict(name)
    return proposals


def edit(row, proposals, threshold):
    stem = row["question_stem"]
    accepted = {
        pos: r.winner
        for pos, r in proposals.items()
        if r.confidence > 0 and r.confidence >= threshold and valid(stem[slice(*pos)], r.winner)
    }
    changes = {}
    for (i, j), target in accepted.items():
        if not any(a < j and b > i and (a, b) != (i, j) for a, b in accepted):
            changes[i, j] = target
    edits = [
        dict(
            field="question_stem",
            start=i,
            end=j,
            text=stem[i:j],
            replacement=t,
            span_id=f"question_stem:{i}:{j}",
        )
        for (i, j), t in changes.items()
    ]
    return apply_edits(row, edits)["question_stem"], changes


def coverage_cut(confidences, target):
    """Nearest feasible number of edited questions. Prefer less editing on ties."""
    values = np.asarray(confidences)
    levels, freq = np.unique(values[values > 0], return_counts=True)
    if not len(levels) or target <= 0:
        return float(np.finfo(float).max)
    if target * 2 <= freq[-1] and np.isfinite(levels[-1]):
        return float(np.nextafter(levels[-1], np.inf))
    return float(levels[::-1][np.argmin(abs(freq[::-1].cumsum() - target))])


def shortlist(labels, scores, width=5):
    if width < 1 or not np.isfinite(scores).all() or len(labels) != len(scores):
        raise ValueError("Invalid shortlist")
    return np.argsort(-scores, kind="stable")[:width]


def rerank(labels, scores, vectors, anchors):
    """Rerank only the five nearest labels. Return rank decisions separately from admission."""
    ix = shortlist(labels, scores)
    top = [labels[i] for i in ix]
    return neighborhood(top, scores[ix], vectors[ix], anchors)


def admit(ranking, gate):
    """Reuse the retrieval confidence. Abstain on a tie, even if the gate was confident."""
    return Ranking(ranking.winner, gate.confidence if ranking.confidence > 0 else 0.0)


def rescue(original, alternative, cutoff):
    """Preserve V1 decisions. Require a valid alternative only at small non-tied gaps."""
    combined = dict(original)
    for pos, base in original.items():
        if any(
            other.confidence >= 0.10 and i < pos[1] and j > pos[0] for (i, j), other in original.items()
        ):
            continue
        if 0 < base.confidence < 0.10:
            alt = alternative[pos]
            if alt.confidence > 0 and alt.confidence >= cutoff:
                combined[pos] = Ranking(alt.winner, 0.10)
    return combined


def relative_rewrite(row, names, inventory, vectors, cutoff):
    """Standalone V1 plus distance-ratio rescue, using only cached LaBSE embeddings."""
    labels = sorted(inventory.values())

    def rank(name):
        scores = np.stack([vectors[t] for t in labels]) @ vectors[name]
        return best(labels, scores), relative(labels, scores)

    both = choose(row["question_stem"], names, inventory, rank)
    scores = rescue({p: x for p, (x, y) in both.items()}, {p: y for p, (x, y) in both.items()}, cutoff)
    return edit(row, scores, 0.10)
