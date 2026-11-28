#!/usr/bin/env bash
# After downloading /workspace/queue_results/methodL into method_6lang_fixedL_20261125/results/methodL:
#   1 verify every package sha256   2 unpack each model package into results/unpacked/<model>   3 compare_methodL.py per model   4 one 7-model table
# Usage: bash analysis_methodL_20261125/run_after_download.sh   (from the project root). Writes only under method_6lang_fixedL_20261125/results/unpacked
#   and analysis_methodL_20261125/out_<model>, summary_7models.csv. Nothing is deleted.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
RES=${RES:-method_6lang_fixedL_20261125/results/methodL}; UNP=${UNP:-method_6lang_fixedL_20261125/results/unpacked}; OUTA=${OUTA:-analysis_methodL_20261125}; A=analysis_methodL_20261125
MODELS="qwen3_vl_8b qwen3_vl_4b uitars_15_7b internvl35_8b internvl25_8b internvl35_4b minicpm_v45"
[ -d "$RES" ] || { echo "missing $RES"; exit 1; }
for f in $(find "$RES" -name '*.tar.gz.sha256'); do (cd "$(dirname "$f")" && sha256sum -c "$(basename "$f")"); done
mkdir -p "$UNP"
for k in $MODELS; do
  t=$(ls "$RES/$k"/method6L_${k}_results_*.tar.gz 2>/dev/null | grep -v '_smoke' | tail -1 || true)
  [ -n "$t" ] || { echo "$k: no package"; continue; }
  d="$UNP/$k"; [ -d "$d" ] || { mkdir -p "$d"; tar -xzf "$t" -C "$d"; }
  (cd "$d" && [ ! -f results_files.sha256 ] || sha256sum -c --quiet results_files.sha256) && echo "$k: unpacked + inner sha ok ($(basename "$t"))"
  grep -q "FIXED EDITOR" "$d/EDITOR_MODE.txt"
  P=$d/followup_rel_6lang/results/method6L_$k/full/predictions.jsonl
  RS=$(ls model_results_20261118/rstem6_$k/unpacked/followup_rel_6lang/results/rstem6_$k/full/predictions.jsonl)
  SELF=method_6lang_20261119/results/full_$k/unpacked/followup_rel_6lang/results/method6_$k/full/predictions.jsonl
  if [ -f "$SELF" ]; then S=(--self "$SELF"); else S=(); fi
  EXPA=analysis_6lang_20261116/out_${k}_full6/expA_analyze/glmm_rows.csv; [ -f "$EXPA" ] && S+=(--expa "$EXPA")
  python3 -I "$A/compare_methodL.py" --model "$k" --fixed "$P" --rstem "$RS" ${S[@]+"${S[@]}"} --out "$OUTA/out_$k" > "$OUTA/out_$k.log"
done
python3 -I - "$OUTA" $MODELS <<'PY'
import csv, json, sys
from pathlib import Path
a = Path(sys.argv[1]); rows = []
for k in sys.argv[2:]:
    p = a / f"out_{k}" / "summary.json"
    if not p.exists():
        continue
    s = json.loads(p.read_text())
    for sub in ("all", "gui_th", "no_th"):
        v = s[sub]; f = lambda d: f'{v[d]["pp"]} [{v[d]["lo"]}, {v[d]["hi"]}]' if d in v else ""
        rows.append({"model": k, "subset": sub, "n_items": v["n_items"], **{c: v["acc"].get(c, "") for c in ("O", "L_S", "L_H", "V_S", "V_H", "R_stem", "R")},
                     "L_S-O": f("L_S-O"), "L_H-O": f("L_H-O"), "L_H-V_H": f("L_H-V_H"), "unparsed": sum(s["unparsed"].values())})
        t = s.get("vs_T", {}).get(sub)
        if t and "acc" in t:
            g = lambda d: f'{t[d]["pp"]} [{t[d]["lo"]}, {t[d]["hi"]}]' if d in t else ""
            rows[-1].update({"T": t["acc"]["T"], "L_S-T": g("L_S-T"), "L_H-T": g("L_H-T"), "T-O": g("T-O"),
                             "O_agree_expA": s["vs_T"]["O_correct_agreement_between_runs"], "pairs_vs_T": s["vs_T"]["pairs_common"]})
with open(a / "summary_7models.csv", "w", newline="") as fh:
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
print(open(a / "summary_7models.csv").read())
PY
