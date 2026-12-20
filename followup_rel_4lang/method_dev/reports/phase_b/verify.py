"""Portable offline Phase B check. Requires numpy, no model or local workspace."""

from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re

import numpy as np

ROOT = Path(__file__).resolve().parent


def load(name):
    with gzip.open(ROOT / (name + ".json.gz"), "rt") as f:
        return json.load(f)


def effect(items, delta, test=False):
    groups = defaultdict(list)
    for key, x in zip(items, delta, strict=True):
        groups[key].append(x)
    totals, sizes = np.array([(sum(groups[k]), len(groups[k])) for k in sorted(groups)]).T
    rng = np.random.default_rng(20261109)
    ix = rng.integers(len(groups), size=(10000, len(groups)))
    ci = np.percentile(100 * totals[ix].sum(1) / sizes[ix].sum(1), [2.5, 97.5])
    out = dict(items=len(groups), pairs=len(delta), delta_pp=100 * np.mean(delta), ci95=ci.tolist())
    if test:
        extreme = 0
        for _ in range(100):
            signs = 2 * rng.integers(2, size=(1000, len(groups))) - 1
            extreme += int((abs(signs @ totals) >= abs(totals.sum())).sum())
        out["p"] = (1 + extreme) / 100001
    return out


def point(t, raw):
    m = re.fullmatch(r"\(\s*([0-9]{1,4})\s*,\s*([0-9]{1,4})\s*\)", raw)
    if not m or max(map(int, m.groups())) > 1000:
        return None
    x, y = [n * int(v) / 1000 for n, v in zip(t["image_size"], m.groups(), strict=True)]
    l, top, r, bottom = t["gt_bbox"]
    return int(l <= x <= r and top <= y <= bottom)


def flips(a, b):
    return [int((a > b).sum()), int((a < b).sum())]


def main():
    assert __debug__
    summary = json.loads((ROOT / "summary.json").read_text())
    extra = {}
    development = {}
    paired = {}
    for model in summary["contracts"]:
        for split in ("development", "heldout"):
            key = model + "_" + split
            data = load(key)
            arms, rows = data["arms"], data["rows"]
            ids = [tuple(r[:3]) for r in rows]
            assert len(set(ids)) == len(rows) == (4740 if split == "development" else 6200)
            assert ids == paired.setdefault(split, ids)
            s = summary[model][split]
            scores = {}
            checks = {}
            for i, a in enumerate(arms):
                scores[a] = np.array([int(r[5][i][0] == r[4]) for r in rows])
                for j, metric in enumerate(["generation", "first_token"]):
                    g = s[metric]["all"]
                    assert g["arms"][i] == a
                    assert sum(r[5][i][j] == r[4] for r in rows) == g["correct"][i]
                    assert sum(r[5][i][j] is None for r in rows) == g["unparsed"][a]
                if a.startswith("b_"):
                    assert (
                        sum(a in r[7] for r in rows)
                        == summary["ready"]["counts"][model + "/" + split][a]
                    )
                same = np.array([r[6][i] == r[6][arms.index("proposed")] for r in rows])
                v = scores["proposed"] if "proposed" in scores else None
                checks[a] = dict(
                    changed_vs_O=sum(r[6][i] != r[6][0] for r in rows), changed_vs_V1=int((~same).sum())
                )
                if a.startswith("b_"):
                    checks[a]["same_text_flips_vs_V1"] = flips(scores[a][same], v[same])
                    assert sum(checks[a]["same_text_flips_vs_V1"]) == s["unchanged_text_flips"][a]
            extra[key] = checks
            if split == "development":
                development[model] = dict(
                    zip(
                        ids,
                        zip(scores["original"], scores["proposed"], scores["margin_000"]),
                        strict=True,
                    )
                )
            if split == "heldout":
                items = [r[0] for r in rows]
                paired[model] = scores["b_inline"] - scores["proposed"]
                for a, b in [
                    ("proposed", "original"),
                    ("b_inline", "original"),
                    ("proposed", "t_matched_positions"),
                    ("proposed", "t_stem_auto"),
                ]:
                    checks[a + "-" + b] = effect(items, scores[a] - scores[b])
    first = effect(items, sum(paired[m] for m in summary["contracts"]) / 2, True)
    trials = load("ground")
    assert len({r["pair_id"] for r in trials}) == len(trials) == 1896
    buckets = defaultdict(list)
    invalid = Counter()
    for t in trials:
        pid, src, gui = t["pair_id"].rsplit("::", 2)
        assert pid == t["parallel_id"]
        ans = [point(t, raw) for raw in t["raw"]]
        invalid.update(i for i, x in enumerate(ans) if x is None)
        o, ref, v, inline = t["texts"]
        cat = "unchanged" if o == v else "matches_R" if v == ref else "other_edit"
        a, b, _ = development["qwen3_vl_8b"][pid, src, gui]
        row = [x or 0 for x in ans] + [a, b]
        for group in (
            "all",
            cat,
            t["decision"],
            t["decision"] + "_in_ocr_" + str(t["ref_in_inventory"]),
            "no_margin_" + str(t.get("no_margin_matches_ref")),
            "gui_" + gui,
            "hit_change_" + str(row[2] - row[0]),
        ):
            buckets[group].append(row)
    extra["margin_replay"] = {}
    for name, pairs in development.items():
        extra["margin_replay"][name] = {}
        for match in (True, False):
            subset = [
                pairs[tuple(t["pair_id"].rsplit("::", 2))]
                for t in trials
                if t.get("no_margin_matches_ref") is match
            ]
            extra["margin_replay"][name][str(match)] = dict(
                n=len(subset), correct=np.sum(subset, axis=0).tolist()
            )
    g = summary["grounding"]
    assert [invalid[i] for i in range(4)] == g["invalid"]
    extra["ground"] = {}
    for group, rows in buckets.items():
        o, ref, v, inline, a, b = np.array(rows).T
        extra["ground"][group] = dict(
            n=len(rows),
            correct=np.sum(rows, axis=0).tolist(),
            ground_flips=flips(v, o),
            mcq_flips=flips(b, a),
            ref_minus_v_flips=flips(ref, v),
        )
    o, ref, v, inline, a, b = np.array(buckets["all"]).T
    assert g["correct"] == extra["ground"]["all"]["correct"][:4]
    items = [t["parallel_id"] for t in trials]
    for name, mask in {
        "no_th_gui": np.array([not t["pair_id"].endswith("::th") for t in trials]),
        "no_th": np.array(["th" not in t["pair_id"].rsplit("::", 2)[1:] for t in trials]),
    }.items():
        extra[name] = {
            k: effect(np.array(items)[mask], diff[mask])
            for k, diff in [("ground", v - o), ("mcq", b - a)]
        }
    extra["mcq_ground_subset"] = effect(items, b - a)
    second = effect(items, v - o, True)
    lo, hi = sorted([first, second], key=lambda x: x["p"])
    lo["holm"] = min(1, 2 * lo["p"])
    hi["holm"] = max(hi["p"], lo["holm"])
    assert summary["primary"] == dict(inline_minus_v1=first, ground_v1_minus_o=second)
    print(json.dumps(extra, indent=2, default=int))


if __name__ == "__main__":
    main()
