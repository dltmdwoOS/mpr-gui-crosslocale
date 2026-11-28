"""Descriptive comparison for the FIXED-EDITOR method rerun (2026-11-25), one solver model.
Conditions: O, R_stem, R (from the model's R_stem/R_opts 6-language run), L_S / L_H (fixed Qwen3-8B edit = cells L-D-S / L-D-H, stored as M_S / M_H in
results/method6L_<model>), and, when given, V_S / V_H (11/19 self-edit, stored as M_S / M_H in results/method6_<model>).
Preliminary: no pre-registered analysis plan for the method runs. Same estimator as compare_method6.py (11/20): pairs joined on pair_id,
item-cluster bootstrap over parallel_id, seed 20261109, B 10,000; only items with every condition present.
Translation baseline (added 2026-11-25, user request): --expa <analysis_6lang_20261116/out_<model>_full6/expA_analyze/glmm_rows.csv> = the exact rows of the
main Exp A analysis (4,736 pairs x O/T/R; T = stem names and options machine-translated by Gemma 3 12B without the screen). Block "vs_T" compares
T with L_S / L_H on the pairs present in BOTH runs (item-cluster bootstrap as above). Exp A is a separate run of the same solver, so the block also
reports how often the O answers of the two runs agree on those pairs (same pair, same original question) as a check that the runs are comparable.
Usage: python3 -I compare_methodL.py --model KEY --fixed <method6L predictions.jsonl> --rstem <rstem6 predictions.jsonl> [--self <method6 predictions.jsonl>] [--expa glmm_rows.csv] --out DIR
"""
import argparse, csv, json
from collections import defaultdict
from pathlib import Path
import numpy as np

SEED, B = 20261109, 10_000
ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True); ap.add_argument("--fixed", type=Path, required=True); ap.add_argument("--rstem", type=Path, required=True)
ap.add_argument("--self", dest="selfedit", type=Path, default=None); ap.add_argument("--out", type=Path, required=True)
ap.add_argument("--expa", type=Path, default=None, help="Exp A glmm_rows.csv of this model (translation baseline T)")
a = ap.parse_args()

CONDS = ["O", "R_stem", "R", "L_S", "L_H"] + (["V_S", "V_H"] if a.selfedit else [])
DIFFS = [("L_S", "O"), ("L_H", "O"), ("L_H", "L_S"), ("L_S", "R_stem"), ("L_H", "R")] + ([("L_S", "V_S"), ("L_H", "V_H"), ("V_H", "O")] if a.selfedit else [])


def load(path, rename=None, keep=None):
    out = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("split", "main") != "main":
            continue
        c = (rename or {}).get(r["condition"], r["condition"])
        if keep and c not in keep:
            continue
        out[(r["pair_id"], c)] = {**r, "condition": c}
    return out


fixed = load(a.fixed, {"M_S": "L_S", "M_H": "L_H"}, {"L_S", "L_H"})
rows = load(a.rstem, keep={"O", "R_stem", "R"})
rows.update(fixed)
if a.selfedit:
    rows.update(load(a.selfedit, {"M_S": "V_S", "M_H": "V_H"}, {"V_S", "V_H"}))
pairs = {p for p, c in fixed}
rows = {k: v for k, v in rows.items() if k[0] in pairs}
cnt = defaultdict(int)
for p, c in rows:
    cnt[p] += 1
missing = sorted(p for p in pairs if cnt[p] != len(CONDS))
unparsed = {c: sum(1 for (p, cc), r in rows.items() if cc == c and not r.get("parse_success", True)) for c in CONDS}


def boot(sub=None, rows=rows, CONDS=CONDS, DIFFS=DIFFS):
    acc = defaultdict(lambda: defaultdict(list))
    for (pid, c), r in rows.items():
        if sub and not sub(r):
            continue
        acc[r["parallel_id"]][c].append(float(bool(r["correct"])))
    items = [i for i in sorted(acc) if set(acc[i]) == set(CONDS)]
    if not items:
        return {"n_items": 0}
    m = np.array([[np.mean(acc[i][c]) for c in CONDS] for i in items])
    k = {c: j for j, c in enumerate(CONDS)}
    rng = np.random.default_rng(SEED); idx = rng.integers(0, len(m), size=(B, len(m)))
    res = {"n_items": len(items), "acc": {c: round(100 * m[:, k[c]].mean(), 2) for c in CONDS}}
    for x, y in DIFFS:
        d = m[:, k[x]] - m[:, k[y]]
        draws = np.round(d[idx].mean(axis=1), 12)
        res[f"{x}-{y}"] = {"pp": round(100 * d.mean(), 2), "lo": round(100 * np.percentile(draws, 2.5), 2), "hi": round(100 * np.percentile(draws, 97.5), 2)}
    return res


summary = {"model": a.model, "editor": "fixed Qwen/Qwen3-8B @47719a24 (L-D-S, L-D-H)", "pairs": len(pairs), "pairs_missing_condition": len(missing),
           "unparsed": unparsed, "inputs": {"fixed": str(a.fixed), "rstem": str(a.rstem), "self": str(a.selfedit) if a.selfedit else None},
           "all": boot()}
for g in ("en", "zh", "th", "ru", "fr", "ja"):
    summary[f"gui_{g}"] = boot(lambda r, g=g: r["gui_language"] == g)
summary["no_th"] = boot(lambda r: r["gui_language"] != "th" and r["query_language"] != "th")
if a.expa:
    import csv as _csv
    ex = {}
    for r in _csv.DictReader(open(a.expa, encoding="utf-8")):
        if r["condition"] in ("O", "T"):
            ex[(r["pair"], "T" if r["condition"] == "T" else "O_expA")] = {"pair_id": r["pair"], "parallel_id": r["item"], "query_language": r["query_language"],
                                                "gui_language": r["gui_language"], "correct": int(r["correct"]), "condition": "T" if r["condition"] == "T" else "O_expA"}
    common = sorted({p for p, c in ex} & pairs)
    common = [p for p in common if (p, "T") in ex and (p, "O_expA") in ex and all((p, c) in rows for c in CONDS)]
    rows_t = {(p, c): rows[(p, c)] for p in common for c in CONDS}
    rows_t.update({(p, c): ex[(p, c)] for p in common for c in ("T", "O_expA")})
    CT = ["O", "O_expA", "T"] + [c for c in CONDS if c != "O"]
    DT = [("L_S", "T"), ("L_H", "T"), ("T", "O"), ("O_expA", "O")] + ([("V_H", "T")] if a.selfedit else [])
    agree = sum(int(bool(rows[(p, "O")]["correct"])) == ex[(p, "O_expA")]["correct"] for p in common)
    summary["vs_T"] = {"pairs_common": len(common), "pairs_fixed_only": len(pairs) - len(common), "expa_rows": str(a.expa),
                       "O_correct_agreement_between_runs": round(agree / max(len(common), 1), 4),
                       "all": boot(rows=rows_t, CONDS=CT, DIFFS=DT),
                       "gui_th": boot(lambda r: r["gui_language"] == "th", rows=rows_t, CONDS=CT, DIFFS=DT),
                       "no_th": boot(lambda r: r["gui_language"] != "th" and r["query_language"] != "th", rows=rows_t, CONDS=CT, DIFFS=DT)}
a.out.mkdir(parents=True, exist_ok=True)
(a.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
with open(a.out / "table.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["subset", "n_items"] + CONDS + [f"{x}-{y}" for x, y in DIFFS])
    for s, v in summary.items():
        if isinstance(v, dict) and "acc" in v:
            w.writerow([s, v["n_items"]] + [v["acc"][c] for c in CONDS] + [f'{v[f"{x}-{y}"]["pp"]} [{v[f"{x}-{y}"]["lo"]}, {v[f"{x}-{y}"]["hi"]}]' for x, y in DIFFS])
    if "vs_T" in summary:
        t = summary["vs_T"]; ct = list(t["all"]["acc"]); dt = [k for k in t["all"] if "-" in k]
        w.writerow([]); w.writerow([f"vs_T (common pairs {t['pairs_common']}, O agreement between runs {t['O_correct_agreement_between_runs']})"])
        w.writerow(["subset", "n_items"] + ct + dt)
        for sname in ("all", "gui_th", "no_th"):
            v = t[sname]; w.writerow([sname, v["n_items"]] + [v["acc"][c] for c in ct] + [f'{v[d]["pp"]} [{v[d]["lo"]}, {v[d]["hi"]}]' for d in dt])
print(open(a.out / "table.csv").read()); print("pairs", len(pairs), "missing", len(missing), "unparsed", unparsed)
