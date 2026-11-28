#!/usr/bin/env bash
# Run on the Mac AFTER the held-out Gemma translation finished (expA_translation_heldout_20261125/work/translations_gemma.jsonl, 5,930 groups needed):
#   1 build_T_6lang.py --tag gemma (R self-check on every pair)  2 source/heldout_O.jsonl + heldout_T.jsonl + lock into the addon
#   3 package tar + SHA256SUMS   4 upload_heldout/ with run_heldout_all.sh, the package, UPLOAD_SHA256SUMS_HELDOUT
# Nothing on the server is touched. Writes only under heldout_prep/ and expA_translation_heldout_20261125/work/.
set -euo pipefail
B="/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스"; T="$B/expA_translation_heldout_20261125"; HP="$B/method_6lang_fixedL_20261125/heldout_prep"
X="$HP/package/solve_addon_H/followup_rel_6lang/method6"; UP="$HP/upload_heldout"
python3 -I - "$T/work/translations_gemma.jsonl" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
keys = {(r["parallel_id"], r["src_lang"], r["tgt_lang"]) for r in rows}
bad = sum(not r["parse_ok"] for r in rows)
print("translation groups", len(keys), "rows", len(rows), "parse failures", bad)
need = {(r["parallel_id"], r["query_language"], r["gui_language"]) for r in map(json.loads, open(sys.argv[1].replace("translations_gemma.jsonl", "span_inventory.jsonl"), encoding="utf-8"))}
assert need <= keys, f"translation not finished: {len(need - keys)} groups missing"
PY
(cd "$T" && python3 -I build_T_6lang.py --translations work/translations_gemma.jsonl --tag gemma > work/T_gemma_build.log)
tail -n 25 "$T/work/T_gemma_build.log"
python3 -I - "$T/work" "$X/source" <<'PY'
import hashlib, json, sys
from pathlib import Path
w, src = Path(sys.argv[1]), Path(sys.argv[2])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
O = sorted((json.loads(l) for l in open(w / "OR_gemma_conditions.jsonl", encoding="utf-8") if json.loads(l)["condition"] == "O"), key=lambda r: r["pair_id"])
T = sorted((json.loads(l) for l in open(w / "T_gemma_conditions.jsonl", encoding="utf-8")), key=lambda r: r["pair_id"])
assert len(O) == len(T) == 6200 and [r["pair_id"] for r in O] == [r["pair_id"] for r in T]
src.mkdir(parents=True, exist_ok=True)
for name, rows in (("heldout_O.jsonl", O), ("heldout_T.jsonl", T)):
    (src / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
lock = {"schema": "heldout-source-v1", "pairs": len(O), "files_sha256": {n: sha(src / n) for n in ("heldout_O.jsonl", "heldout_T.jsonl")},
        "from": {"OR_gemma_conditions.jsonl": sha(w / "OR_gemma_conditions.jsonl"), "T_gemma_conditions.jsonl": sha(w / "T_gemma_conditions.jsonl"),
                 "translations_gemma.jsonl": sha(w / "translations_gemma.jsonl"), "pairs_new.jsonl": sha(w / "pairs_new.jsonl")},
        "T": "Gemma 3 12B (mlx-community/gemma-3-12b-it-4bit @86cc6a8d, greedy) names + options translation without the screen, as Exp A"}
(src / "heldout_source_lock.json").write_text(json.dumps(lock, ensure_ascii=False, indent=1) + "\n")
print("source written:", lock["files_sha256"])
PY
TMPX=$(mktemp -d); cp -R "$X" "$TMPX/method6"   # local check of the OT set with the real T (a copy; nothing of it is uploaded)
python3 -I "$TMPX/method6/build_heldout_conditions.py" qwen3_vl_8b /nonexistent --ot-only --pairs-expected "$(python3 -I -c "import json;print(json.load(open('$X/source/heldout_source_lock.json'))['pairs'])")"
python3 -I - "$TMPX/method6/inputs/qwen3_vl_8b/OT/method6_conditions.jsonl" "$HP/heldout_inputs.jsonl" <<'PY'
import json, sys
ot = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
ed = {r["pair_id"]: r for r in map(json.loads, open(sys.argv[2], encoding="utf-8"))}
assert len(ot) == 2 * len(ed) and {r["pair_id"] for r in ot} == set(ed)
for r in ot:
    if r["condition"] == "M_S":
        e = ed[r["pair_id"]]
        assert (r["question_stem"], r["options"], r["image_path"], r["image_sha256"]) == (e["question_stem"], e["options"], e["image_path"], e["image_sha256"]), r["pair_id"]
print("local OT check ok:", len(ot), "rows; O == editor input for every pair")
PY
rm -rf "$TMPX" "$X/inputs" "$X/__pycache__"
(cd "$X" && find . -type f ! -name SHA256SUMS | sed 's#^\./##' | sort | xargs shasum -a 256 > SHA256SUMS)
(cd "$HP/package" && find . -type f ! -name SHA256SUMS -not -path '*/__pycache__/*' | sed 's#^\./##' | sort | xargs shasum -a 256 > SHA256SUMS)
mkdir -p "$UP"; rm -f "$UP"/*
COPYFILE_DISABLE=1 tar -czf "$UP/heldout_package_20261125.tar.gz" -C "$HP/package" --exclude '__pycache__' .
cp "$HP/package/run_heldout_all.sh" "$UP/"
(cd "$UP" && shasum -a 256 run_heldout_all.sh heldout_package_20261125.tar.gz ../../upload/internvl25_rel6_frja_images_20261116.tar | sed 's#\.\./\.\./upload/##' > UPLOAD_SHA256SUMS_HELDOUT)
cat "$UP/UPLOAD_SHA256SUMS_HELDOUT"; ls -la "$UP"
