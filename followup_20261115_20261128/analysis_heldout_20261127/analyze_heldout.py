"""Held-out analysis, fixed by ANALYSIS_PLAN_HELDOUT_20261126.md (sha256 9e7bcd42...) and the addendum (edfebd66...).
Per model: accuracy of O, T, L-D-S (LS), L-D-H (LH) on the 6,200 held-out pairs. Accuracy = correct / all pairs of the condition
(unparsed = wrong). 95% CI: item-cluster bootstrap over parallel_id (10,000, seed 20261109, percentile), ratio of sums.
Primary: LH-T, LH-O. Secondary: LS-T, LS-O, LH-LS; subsets gui th / not th, heldout_group, text_dependency, without source_issue pairs.
Exploratory (addendum, not in the original plan): number of names extracted from the question (1 vs 2+ vs extraction failed).
Also reports item-weighted accuracy (mean of item means, as the main 158-item report) for comparison only.
usage: python3 -I analyze_heldout.py <model_key> <extracted package dir x/> <out dir>
"""
import json, sys
from collections import defaultdict, Counter
from pathlib import Path
import numpy as np

SEED, B = 20261109, 10_000
BASE = Path("/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스")
HP = BASE / "method_6lang_fixedL_20261125/heldout_prep"
EDIT = BASE / "method_6lang_fixedL_20261125/results/heldout/edit_x"
model, X, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
MAP = {("OT", "M_S"): "O", ("OT", "M_H"): "T", ("L", "M_S"): "LS", ("L", "M_H"): "LH"}
CONDS = ["O", "T", "LS", "LH"]

rows = {}
for s in ("OT", "L"):
    f = X / f"followup_rel_6lang/results/heldout_{model}/{s}/full/predictions.jsonl"
    for l in f.open(encoding="utf-8"):
        r = json.loads(l)
        rows[(r["pair_id"], MAP[(s, r["condition"])])] = r      # last attempt wins
labels = {r["pair_id"]: r for r in map(json.loads, (HP / "heldout_labels_PRIVATE.jsonl").open(encoding="utf-8"))}
inputs = {r["pair_id"]: r for r in map(json.loads, (HP / "heldout_inputs.jsonl").open(encoding="utf-8"))}
assert len(labels) == 6200
pairs = sorted(labels)
miss = [(p, c) for p in pairs for c in CONDS if (p, c) not in rows]
assert not miss, f"missing {len(miss)} e.g. {miss[:3]}"
for (p, c), r in rows.items():
    assert r["gold_answer"] == labels[p]["gold_answer"], p
# names per pair from the frozen edit (L-D-H rewrite records carry the extracted referents; None = extraction failed)
nref = {}
for l in (next(EDIT.rglob("edit_L/rewrite_L-D-H.jsonl"))).open(encoding="utf-8"):
    r = json.loads(l); refs = r.get("extracted_referents")
    nref[r["pair_id"]] = "fail" if refs is None else ("1" if len(refs) == 1 else "0" if len(refs) == 0 else "2+")
assert set(nref) == set(pairs)

def stats(keep, diffs):
    by = defaultdict(lambda: np.zeros((len(CONDS), 2)))
    for p in pairs:
        if not keep(p):
            continue
        it = labels[p] and inputs[p]["parallel_id"]
        for j, c in enumerate(CONDS):
            by[it][j] += (float(bool(rows[(p, c)]["correct"])), 1.0)
    items = sorted(by)
    if not items:
        return {"n_pairs": 0}
    M = np.stack([by[i] for i in items])            # items x conds x (correct, n)
    k = {c: j for j, c in enumerate(CONDS)}
    acc = lambda A: A[..., 0].sum(-2) / A[..., 1].sum(-2)
    pt = acc(M)
    rng = np.random.default_rng(SEED); idx = rng.integers(0, len(items), size=(B, len(items)))
    bs = M[idx]                                     # B x items x conds x 2
    bacc = bs[..., 0].sum(1) / bs[..., 1].sum(1)    # B x conds
    res = {"n_items": len(items), "n_pairs": int(M[:, 0, 1].sum()), "acc": {c: round(100 * pt[k[c]], 2) for c in CONDS},
           "acc_item_weighted": {c: round(100 * float(np.mean(M[:, k[c], 0] / M[:, k[c], 1])), 2) for c in CONDS}}
    for x, y in diffs:
        d = bacc[:, k[x]] - bacc[:, k[y]]
        res[f"{x}-{y}"] = {"pp": round(100 * (pt[k[x]] - pt[k[y]]), 2), "lo": round(100 * np.percentile(d, 2.5), 2), "hi": round(100 * np.percentile(d, 97.5), 2)}
    return res

PRIMARY = [("LH", "T"), ("LH", "O")]
ALL = PRIMARY + [("LS", "T"), ("LS", "O"), ("LH", "LS"), ("T", "O")]
g = lambda p: inputs[p]["gui_language"]
subsets = {
    "all": lambda p: True,
    "gui_th": lambda p: g(p) == "th", "gui_not_th": lambda p: g(p) != "th",
    **{f"group_{v}": (lambda v: lambda p: labels[p]["heldout_group"] == v)(v) for v in ("pilot", "excluded", "noncandidate")},
    **{f"textdep_{v}": (lambda v: lambda p: labels[p]["text_dependency"] == v)(v) for v in sorted({str(l["text_dependency"]) for l in labels.values()})},
    "without_source_issue": lambda p: not labels[p]["source_issue"],
    **{f"EXPLORATORY_names_{v}": (lambda v: lambda p: nref[p] == v)(v) for v in ("0", "1", "2+", "fail")},
}
res = {"model": model, "plan_sha256": "9e7bcd4272a1b41a3a05069e7faf1eeeab4eedbad1e0c65e522336f584280b60",
       "unparsed": {c: sum(1 for p in pairs if not rows[(p, c)].get("parse_success", True)) for c in CONDS},
       "note_20_mapping_items": "exclusion of the 20 mapping-audit items NOT applied: list file not yet located (확인 필요)",
       "names_per_pair": dict(Counter(nref.values()))}
for name, f in subsets.items():
    res[name] = stats(f, ALL)
(OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
a = res["all"]
print(model, "acc", a["acc"], "unparsed", res["unparsed"])
for x, y in ALL:
    d = a[f"{x}-{y}"]; print(f"  {x}-{y}: {d['pp']:+.2f} [{d['lo']:+.2f}, {d['hi']:+.2f}]")
for s in ("gui_th", "gui_not_th", "EXPLORATORY_names_1", "EXPLORATORY_names_2+", "EXPLORATORY_names_fail"):
    r = res[s]; 
    if r.get("n_pairs"): print(f" {s} n={r['n_pairs']}: LH-T {r['LH-T']['pp']:+.2f} [{r['LH-T']['lo']:+.2f},{r['LH-T']['hi']:+.2f}]  LH-O {r['LH-O']['pp']:+.2f} [{r['LH-O']['lo']:+.2f},{r['LH-O']['hi']:+.2f}]")
