"""Cluster paired estimates for the Phase B campaign."""

from collections import defaultdict
import numpy as np

from .phase_b_inputs import OUT, OLD, a, p, prev, q
from .statistics import stats


def primary(items, delta):
    groups = defaultdict(list)
    for item, value in zip(items, delta, strict=True):
        groups[item].append(value)
    sums = np.array([sum(groups[k]) for k in sorted(groups)])
    counts = np.array([len(groups[k]) for k in sorted(groups)])
    rng = np.random.default_rng(20261109)
    draws = rng.integers(len(sums), size=(10000, len(sums)))
    boot = 100 * sums[draws].sum(1) / counts[draws].sum(1)
    extreme = 0
    for _ in range(100):
        sim = (rng.integers(2, size=(1000, len(sums))) * 2 - 1) @ sums
        extreme += int((abs(sim) >= abs(sums.sum())).sum())
    return dict(
        items=len(groups),
        pairs=len(delta),
        delta_pp=100 * float(np.mean(delta)),
        ci95=np.percentile(boot, [2.5, 97.5]).tolist(),
        p=(extreme + 1) / 100001,
    )


def compare(rows, labels, arms, contrasts):
    pairs = {r["pair_id"]: r["parallel_id"] for r in rows}
    y = {r["pair_id"]: [int(x == r["gold_answer"]) for x in labels[r["pair_id"]]] for r in rows}
    data = stats(pairs, y, contrasts)
    data["arms"] = arms
    data["accuracy_pct"] = dict(zip(arms, [100 * n / len(rows) for n in data["correct"]]))
    data["unparsed"] = {arm: sum(labels[k][i] is None for k in pairs) for i, arm in enumerate(arms)}
    data["flips"] = {
        k: [sum(v[i] > v[j] for v in y.values()), sum(v[i] < v[j] for v in y.values())]
        for k, (i, j) in contrasts.items()
    }
    return data


def analyze():
    report = {}
    contrasts_by_model = []
    for model in prev.MODELS:
        report[model] = {}
        for split in ("development", "heldout"):
            data = p.oi.read_rows(OUT / model / split / "outcomes.jsonl.gz")
            rows = [x["meta"] for x in data]
            arms = list(data[0]["arms"])
            contrasts = {}
            for arm in arms:
                for base in ("original", "proposed", "retrieved_hint"):
                    if arm.startswith("b_") and base in arms:
                        contrasts[arm + "-" + base] = (arms.index(arm), arms.index(base))
            groups = prev.o.groups(rows, set())
            groups["no_th_gui"] = [r for r in rows if r["gui_language"] != "th"]
            groups["no_th"] = [r for r in groups["no_th_gui"] if r["source_language"] != "th"]
            out = {"mean_prompt_tokens": {k: float(np.mean([x["arms"][k][2] for x in data])) for k in arms}}
            for i, metric in enumerate(["generation", "first_token"]):
                labels = {x["meta"]["pair_id"]: [x["arms"][k][i] for k in arms] for x in data}
                out[metric] = {
                    name: compare(sub, labels, arms, contrasts)
                    for name, sub in groups.items()
                    if sub and (name == "all" or i == 0 and not name.startswith("stem_"))
                }
            base = p.oi.read_rows(OLD / split / "proposed.jsonl.gz")
            out["cost"] = q.read_json(OUT / model / split / "cost.json")
            out["unchanged_text_flips"] = {}
            for arm in arms:
                if arm.startswith("b_"):
                    variant = p.oi.read_rows(OUT / f"{split}_{arm[2:]}.jsonl.gz")
                    out["unchanged_text_flips"][arm] = sum(
                        (x["arms"][arm][0] == r["gold_answer"])
                        != (x["arms"]["proposed"][0] == r["gold_answer"])
                        for x, r, v in zip(data, base, variant, strict=True)
                        if r["question_raw"] == v["question_raw"]
                    )
            report[model][split] = out
            if split == "heldout":

                def delta(row, base):
                    gold = row["meta"]["gold_answer"]
                    return int(row["arms"]["b_inline"][0] == gold) - int(row["arms"][base][0] == gold)

                contrasts_by_model.append(
                    (
                        [x["meta"]["pair_id"] for x in data],
                        np.array([delta(x, "proposed") for x in data]),
                        np.array([delta(x, "retrieved_hint") for x in data]),
                    )
                )
    first, second = contrasts_by_model
    if first[0] != second[0]:
        raise ValueError("Unpaired predictions")
    items = [r["parallel_id"] for r in rows]
    main = primary(items, (first[1] + second[1]) / 2)
    report["intern_minus_qwen"] = {
        name: primary(items, second[i] - first[i])
        for i, name in [(1, "inline_minus_v1"), (2, "inline_minus_hint")]
    }
    with p.journal(OUT / "qwen3_vl_8b") as db:
        ground = p.records(db, "grounding")
    trials = p.oi.read_rows(OUT / "ground.jsonl.gz")
    answers = [ground[t["pair_id"]]["answers"] for t in trials]
    scores = np.array([[int(x["point_in_gt_box"]) for x in row] for row in answers])
    items = [t["parallel_id"] for t in trials]
    grounding = primary(items, scores[:, 2] - scores[:, 0])
    report["grounding"] = dict(
        arms=["O", "R", "V1", "Inline"],
        correct=scores.sum(0).tolist(),
        invalid=np.array([[not x["valid_output"] for x in row] for row in answers]).sum(0).tolist(),
        inline_minus_v1=primary(items, scores[:, 3] - scores[:, 2]),
        reference_minus_o=primary(items, scores[:, 1] - scores[:, 0]),
    )
    low, high = sorted([main, grounding], key=lambda x: x["p"])
    low["holm"] = min(1, 2 * low["p"])
    high["holm"] = max(low["holm"], high["p"])
    report["primary"] = dict(inline_minus_v1=main, ground_v1_minus_o=grounding)
    for key in ("extraction", "robustness", "ready", "cost"):
        report[key] = q.read_json(OUT / (key + ".json"))
    a.write_json(OUT / "summary.json", report)
    print("Phase B complete", report["primary"])
