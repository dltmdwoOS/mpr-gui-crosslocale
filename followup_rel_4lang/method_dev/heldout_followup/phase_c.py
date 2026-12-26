"""Development screening only. Exact row replay is a sensitivity estimate, not inference."""
from collections import Counter
import json
import numpy as np
from . import ranking_dev as r
from .gui_ranking import best, relative, choose, edit, valid, coverage_cut

V1 = "proposed"
CONTROLS = {"relative_matched": V1, "ratio80": "absolute_matched"}
MODELS = ("qwen3_vl_8b", "internvl35_4b")
READ = r.p.oi.read_rows


def candidates(data):
    vectors = r.bank("labse")
    groups = [[], []]
    maxima = [[], []]
    folds = np.array([row["fold"] for row in data.values()])
    for row in data.values():
        stem, inv = row["question_stem"], row["inventory"]
        labels = sorted(inv.values())

        def predict(name):
            scores = np.stack([vectors[t] for t in labels]) @ vectors[name]
            return best(labels, scores), relative(labels, scores)

        pairs = choose(stem, row["names"], inv, predict)
        for j in (0, 1):
            group = {pos: pair[j] for pos, pair in pairs.items()}
            groups[j].append(group)
            maxima[j].append(max((v.confidence for p, v in group.items()
                                  if valid(stem[slice(*p)], v.winner)), default=0.))
    absolute, rel = map(np.array, maxima)
    cuts = {V1: [0.10]*5, "ratio80": [0.36]*5}
    for name, scores, target in [
        ("relative_matched", rel, absolute >= .10),
        ("absolute_matched", absolute, rel >= .36),
    ]:
        cuts[name] = [coverage_cut(scores[folds != f], target[folds != f].sum()) for f in range(5)]
    plans = {}
    for name, thresholds in cuts.items():
        j = int(name in CONTROLS)
        plans[name] = [edit(row, group, thresholds[f])
                       for row, group, f in zip(data.values(), groups[j], folds, strict=True)]
        assert all(bool(x[1]) == (mx >= thresholds[f])
                   for x, mx, f in zip(plans[name], maxima[j], folds, strict=True))
    return plans, cuts


def alignment(data, order, plans):
    refs = r.reference_rows(r.a.inputs("main"), "main")
    maps = r.mappings()
    counts = {name: Counter() for name in plans}
    cols = {name: [] for name in plans}
    types = {name: [] for name in plans}
    types["quality"] = []
    for i, ((key, row), orig) in enumerate(zip(data.items(), order, strict=True)):
        stem = row["question_stem"]
        truth = refs[key]["stem"]
        need = {pos: r.w.norm(t) for pos, t in r.expected(row, maps[row["parallel_id"]]).items()
                if t and r.w.norm(t) != r.w.norm(stem[slice(*pos)])}
        base, old = plans[V1][i]
        types["quality"].append("unchanged" if not old else "exact" if base == truth else "other")
        for name, plan in plans.items():
            new, ch = plan[i]
            raw = r.p.render(r.p.fields(dict(row, question_stem=new)))
            cols[name].append(dict(orig, question_raw=raw))
            if name == V1:
                assert raw == row["frozen"]
            c = counts[name]
            c.update(required=len(need), edited=int(new != stem), applied=len(ch),
                     exact=int(new == truth), gained=int(new == truth != base),
                     lost=int(base == truth != new))
            for pos, t in (old | ch).items():
                hit = need.get(pos) == r.w.norm(t)
                if pos in ch:
                    c["correct"] += int(hit)
                if (pos in ch) != (pos in old):
                    c[("add_" if pos in ch else "remove_") + ("hit" if hit else "miss")] += 1
            types[name].append("same" if new == base else "add" if old.keys() < ch.keys()
                               else "remove" if ch.keys() < old.keys() else "mixed")
    assert cols["relative_matched"] == READ(r.ROOT / "relative.jsonl.gz")
    return counts, cols, types


def screen(model, order, cols, types):
    saved = READ(r.OUT / model / "development/outcomes.jsonl.gz")
    assert [s["meta"] for s in saved] == order
    archive = {}
    for name in (V1, "original", "margin_000", "margin_005", "margin_015", "margin_020"):
        if name in saved[0]["arms"]:
            archive[name] = READ(r.OLD / "development" / (name + ".jsonl.gz"))
    assert archive[V1] == cols[V1] and archive["original"] == order
    observed = {}
    for baseline in ("original", "margin_000"):
        groups = {}
        for i, rec in enumerate(saved):
            key = (types["quality"][i] if baseline == "original" else
                   "same" if archive[V1][i] == archive[baseline][i] else "changed")
            c = groups.setdefault(key, Counter())
            x, y = (int(rec["arms"][a][0] == order[i]["gold_answer"]) for a in (baseline, V1))
            c.update(rows=1, wins=int(y>x), losses=int(y<x), net=y-x)
        observed[baseline] = groups
    results = {"observed": observed}
    for name, col in cols.items():
        counts, sources, langs = Counter(), Counter(), Counter()
        items, scores = {}, {}
        for i, (s, row) in enumerate(zip(saved, col, strict=True)):
            j = i // 4 * 4
            full = next((a for a, rows in archive.items() if rows[j:j+4] == col[j:j+4]), None)
            src = next((a for a, rows in archive.items() if rows[i] == row), None)
            sources[src or "unknown"] += 1
            gold = row["gold_answer"]
            x = int(s["arms"][V1][0] == gold)
            if src is None:
                counts["unknown"] += 1
                counts["unknown_v1_correct"] += x
                continue
            y = int(s["arms"][src][0] == gold)
            batch_y = int(s["arms"][full][0] == gold) if full else y
            counts["batch_first_net"] += batch_y-x
            if full:
                counts["exact_batch_net"] += batch_y-x
                counts["exact_batch_changed"] += int(row != archive[V1][i])
            items[i], scores[i] = row["parallel_id"], [x, y]
            group = types[name][i]
            counts[group] += 1
            langs[row["gui_language"]] += y-x
            if y != x:
                counts[group + ("_win" if y else "_loss")] += 1
            counts["net"] += y-x
        counts["min_net"] = counts["net"] - counts["unknown_v1_correct"]
        counts["max_net"] = counts["min_net"] + counts["unknown"]
        counts["new_batch_rows"] = sum(4 for j in range(0, len(col), 4)
            if not any(col[j:j+4] == rows[j:j+4] for rows in archive.values()))
        results[name] = dict(counts=counts, sources=sources, gui_net=langs,
                             matched=r.stats(items, scores, {"vs_v1": (1, 0)}))
    return results


def main():
    data, order = r.inputs()
    assert len(set(o["parallel_id"] for o in order)) == 158
    plans, cuts = candidates(data)
    counts, cols, types = alignment(data, order, plans)
    results = {m: screen(m, order, cols, types) for m in MODELS}
    eligible = [name for name, ctrl in CONTROLS.items() if all(
        model[name]["counts"]["min_net"] > max(0, model[ctrl]["counts"]["max_net"])
        for model in results.values())]
    print(json.dumps(dict(cuts=cuts, alignment=counts, row_estimates=results,
                          eligible=eligible), indent=2))


if __name__ == "__main__":
    main()
