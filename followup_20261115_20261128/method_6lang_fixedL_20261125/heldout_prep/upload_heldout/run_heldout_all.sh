#!/usr/bin/env bash
# HELD-OUT run (decided 2026-11-25) on the SAME RTX 4090 server as the fixed-editor main run (run_methodL_all.sh), started after it:
#   0 wait until METHODL_ALL_STATUS has its FINISHED line (HELDOUT_NO_WAIT=1 skips), then guards + upload check
#   1 reuse the Qwen repo/venv (mpr-gui-crosslocale @6664400) and the method repo (@533633c) of the main run; fr/ja images from the image tar if missing
#   2 PP-OCRv5 inventories for the 1,243 held-out images (same OCR code, config and model files as the 11/19 server-B run: methodL/run_ocr6.py)
#   3 Qwen/Qwen3-8B @47719a24 download again (the main run deleted it)
#   4 edit pilot (120 pairs = 4 held-out items) + the same gate   5 edit full (6,200 pairs, L-D-S + L-D-H) -> packaged at once WITH the per-call cache and the
#                                                                    inventories; then the Qwen3-8B cache is deleted
#   6 solve addon: per solver TWO input sets (build_heldout_conditions.py): OT (M_S = O, M_H = T_gemma) and L (M_S = L-D-S, M_H = L-D-H)
#   7 solve queue for 7 models (queue_heldout.sh = queue_methodL.sh with the two sets; 24,840 inferences per model)
# T (Gemma 3 12B, no screen) was generated on the Mac (expA_translation_heldout_20261125) and ships inside the addon source/. No R / R_stem (no parallel annotations).
# Usage (tmux, /workspace, upload files next to this script): bash run_heldout_all.sh --plan | bash run_heldout_all.sh     Rerun = resume.
# Status: /workspace/HELDOUT_ALL_STATUS. Results: /workspace/queue_results/heldout/. The instance is NOT stopped. Server AGENTS.md / CLAUDE.md are not read.
# Env: GATE_S, GATE_H (0.5), GATE_FALLBACK (0.3), GATE_LIMIT (0.05) as in the main run; SKIP_PILOT_GATE=1 (never by default); HELDOUT_NO_WAIT=1.
set -Eeuo pipefail
W="${W:-/workspace}"; cd "$W"
ST=$W/HELDOUT_ALL_STATUS; WORK=$W/heldout_work; LOGD=$WORK/logs; mkdir -p "$LOGD"
say() { echo "$(date -u +%FT%TZ) heldout: $*" | tee -a "$ST"; }
trap 'say "FAILED at ${CURRENT:-?} (exit $?) - see $LOGD"' ERR
QCOMMIT=666440011f538cd9336794c9965429de640843c3; MCOMMIT=533633c4d059b04da17bad473b4758575d55e7c5
QWEN=$W/mpr-gui-crosslocale; M=$W/mpr-method
ED_ID=Qwen/Qwen3-8B; ED_REV=47719a242beab8f9aecc40ce3928b034dd5dd559
PKG=$WORK/package; EDIT=$WORK/edit_L; EDIT_PILOT=$WORK/edit_L_pilot; INV=$WORK/inventories_heldout.jsonl
ADDON=heldout_solve_addon_20261125.tar.gz; IMAGES_TAR=internvl25_rel6_frja_images_20261116.tar
NPAIRS=6200; NIMG=1243   # 6,210 pairs minus 10 wrong-screenshot pairs (booking_5 fr, forest_5 th)
SOLVERS_ORDER="qwen3_vl_8b qwen3_vl_4b uitars_15_7b internvl35_8b internvl25_8b internvl35_4b minicpm_v45"
UPLOAD_SUMS=UPLOAD_SHA256SUMS_HELDOUT
export PIP_NO_CACHE_DIR=1 PIP_RESUME_RETRIES="${PIP_RESUME_RETRIES:-20}"

if [ "${1:-}" = "--plan" ]; then sed -n '2,11p' "$0"; echo "upload files:"; cat "$W/$UPLOAD_SUMS" 2>/dev/null || echo "(missing $UPLOAD_SUMS)"; exit 0; fi

# ---- 0 wait for the main run, guards, uploads --------------------------------------------------------------------------------------------
CURRENT=wait_main
if [ "${HELDOUT_NO_WAIT:-0}" != 1 ]; then
  # start only after "methodL: FINISHED OK" written AFTER this script started; stop (no start) on a main-run failure; give up after HELDOUT_MAX_WAIT_H (60) h
  base=$(wc -l < "$W/METHODL_ALL_STATUS" 2>/dev/null || echo 0); n=0
  last=$(grep -E "methodL: (start|FAILED at|FINISHED)" "$W/METHODL_ALL_STATUS" 2>/dev/null | tail -1 || true)
  if ! pgrep -f 'run_methodL_all\.sh' >/dev/null && echo "$last" | grep -q "methodL: FINISHED OK"; then base=$(( base - 1 )); fi   # rerun after the main run already ended OK
  while :; do
    new=$(tail -n +"$((base + 1))" "$W/METHODL_ALL_STATUS" 2>/dev/null || true)
    if echo "$new" | grep -q "methodL: FINISHED OK"; then break; fi
    if echo "$new" | grep -q -E "methodL: (FAILED at|FINISHED WITH FAILURES)"; then
      if [ "${HELDOUT_START_AFTER_FAILURES:-0}" = 1 ]; then say "main run reported a failure; starting anyway (HELDOUT_START_AFTER_FAILURES=1)"; break; fi
      say "STOP: the main run reported a failure ($(echo "$new" | grep -E "FAILED at|FINISHED WITH FAILURES" | tail -1 | cut -c1-160)); held-out NOT started"; exit 1
    fi
    [ "$n" -ge $(( ${HELDOUT_MAX_WAIT_H:-60} * 6 )) ] && { say "STOP: waited ${HELDOUT_MAX_WAIT_H:-60} h without a FINISHED line; held-out NOT started"; exit 1; }
    [ $((n % 6)) = 0 ] && say "waiting for the main run to finish (last: $(tail -1 "$W/METHODL_ALL_STATUS" 2>/dev/null | cut -c1-120))"; n=$((n + 1)); sleep 600
  done
  say "main run finished: $(grep "methodL: FINISHED" "$W/METHODL_ALL_STATUS" | tail -1 | cut -c1-160)"
fi
CURRENT=guards
sleep 60   # let the main script exit
if pgrep -f '^(/bin/)?(ba)?sh .*(queue_[A-Za-z0-9_]+\.sh|run_all_overnight\.sh|run_methodL_all\.sh)' >/dev/null; then say "another queue/main script is running - not starting"; exit 1; fi
U=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -dc 0-9); [ "${U:-99999}" -lt 1500 ] || { say "GPU busy (${U} MiB)"; exit 1; }
nvidia-smi --query-gpu=name --format=csv,noheader | grep -q 4090 || { say "GPU is not an RTX 4090"; exit 1; }
CURRENT=upload_check
(cd "$W" && sha256sum -c --quiet "$UPLOAD_SUMS")
say "start; uploads verified; $(df -BG --output=avail "$W" | tail -1 | tr -dc 0-9) GB free"
rm -rf "$PKG"; mkdir -p "$PKG"; tar -xzf "$W/heldout_package_20261125.tar.gz" -C "$PKG"; (cd "$PKG" && sha256sum -c --quiet SHA256SUMS)

# ---- 1 repos of the main run -------------------------------------------------------------------------------------------------------------
CURRENT=repos
[ -x "$QWEN/.venv/bin/python" ] && (cd "$QWEN" && [ "$(git rev-parse HEAD)" = "$QCOMMIT" ]) || { say "Qwen repo/venv of the main run missing or at another commit"; exit 1; }
(cd "$M" && git checkout -q "$MCOMMIT" && [ "$(git rev-parse HEAD)" = "$MCOMMIT" ] && [ -z "$(git status --porcelain --untracked-files=no)" ]) || { say "method repo missing or not clean at ${MCOMMIT:0:7}"; exit 1; }
if [ ! -d "$QWEN/followup_rel_6lang/assets/images" ]; then
  tar -tf "$W/$IMAGES_TAR" > "$LOGD/images_listing.txt"
  if grep -v -E '^followup_rel_6lang(/assets(/images(/[0-9]+(/(fr|ja)(/[^/]+)?)?)?)?)?/?$' "$LOGD/images_listing.txt" | grep -q .; then say "image tar contains unexpected paths"; exit 1; fi
  (cd "$QWEN" && tar -xf "$W/$IMAGES_TAR")
fi
say "repos ok (Qwen ${QCOMMIT:0:7}, method ${MCOMMIT:0:7}); fr/ja images: $(find "$QWEN/followup_rel_6lang/assets/images" -type f | wc -l) files"

# ---- 2 OCR (same commands as the 11/19 method6_chain.sh) ----------------------------------------------------------------------------------
ocr_done() { [ -s "$INV" ] && [ "$(wc -l < "$INV")" -ge "$NIMG" ]; }
if ! ocr_done; then
  CURRENT=ocr_env
  OV=$M/.venv-ocr; BASE_SP=$(ls -d "$QWEN"/.venv/lib/python3.*/site-packages)
  if [ ! -f "$OV/.ready" ]; then
    rm -rf "$OV"; "$QWEN/.venv/bin/python" -m venv "$OV"
    SP=$(ls -d "$OV"/lib/python3.*/site-packages)
    echo "$BASE_SP" > "$SP/zz_torch_from_harness.pth"
    "$OV/bin/python" -m pip install -q --no-cache-dir rapidocr==3.10.0 numpy==1.26.4 opencv-python-headless==4.11.0.86 opt-einsum==3.3.0 requests \
      httpx protobuf Pillow decorator astor networkx typing_extensions safetensors >> "$LOGD/ocr_env.log" 2>&1
    "$OV/bin/python" -m pip install -q --no-cache-dir --no-deps --index-url https://www.paddlepaddle.org.cn/packages/stable/cu130/ paddlepaddle-gpu==3.3.0 >> "$LOGD/ocr_env.log" 2>&1
    "$OV/bin/python" -c 'import torch, paddle, rapidocr, cv2, numpy; assert paddle.__version__=="3.3.0" and numpy.__version__=="1.26.4"; assert paddle.is_compiled_with_cuda(); print("torch", torch.__version__, "paddle", paddle.__version__)' | tee -a "$LOGD/ocr_env.log"
    touch "$OV/.ready"
  fi
  CURRENT=ocr_gpu_check
  "$OV/bin/python" -c 'import torch, paddle; paddle.set_device("gpu:0"); x = paddle.to_tensor([1.0, 2.0]); print("paddle gpu ok", float((x * 2).sum()), paddle.get_device())' 2>&1 | tail -1 | tee -a "$LOGD/ocr_env.log"
  CURRENT=ocr_models
  "$OV/bin/python" "$PKG/methodL/prepare_models6.py" "$PKG/methodL/configs/gpu_ocr_6lang_v1.json" "$M/ppocr_models" >> "$LOGD/ocr_models.log" 2>&1
  say "OCR env + PP-OCRv5 files ready"
  CURRENT=ocr
  (cd "$M" && "$OV/bin/python" "$PKG/methodL/run_ocr6.py" --repo "$M" --data-root "$QWEN" --inputs "$PKG/heldout_inputs.jsonl" \
     --config "$PKG/methodL/configs/gpu_ocr_6lang_v1.json" --model-dir "$M/ppocr_models" --out "$INV") >> "$LOGD/ocr.log" 2>&1
  say "OCR done: $(tail -1 "$LOGD/ocr.log" | cut -c1-200)"
fi
CURRENT=ocr_check
python3 - "$INV" "$NIMG" <<'PY' | tee -a "$ST"
import json, sys
from collections import Counter
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
st = Counter(r["status"] for r in rows); by = {}
for r in rows:
    c = by.setdefault(r["gui_language"], Counter()); c[r["status"]] += 1
print("OCR status", len(rows), dict(st), {k: dict(v) for k, v in sorted(by.items())})
assert len(rows) == int(sys.argv[2]) and len({r["image_sha256"] for r in rows}) == len(rows), "inventory count"
assert st.get("failed", 0) == 0, "OCR failures"
for k, v in by.items():
    assert v.get("empty", 0) <= 0.2 * sum(v.values()), f"too many empty inventories for {k}"
PY
ocr_done

# ---- 3 editor model --------------------------------------------------------------------------------------------------------------------
export HF_HOME="$QWEN/.cache/huggingface" XDG_CACHE_HOME="$QWEN/.cache" TORCH_HOME="$QWEN/.cache/torch" CUDA_VISIBLE_DEVICES=0 HF_HUB_DISABLE_XET=1 \
       OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 TOKENIZERS_PARALLELISM=false
EDCACHE=$HF_HOME/hub/models--${ED_ID//\//--}; SNAP=$EDCACHE/snapshots/$ED_REV
if [ ! -f "$EDIT/COMPLETE" ]; then
  CURRENT=editor_download
  ok=0; for i in 1 2 3; do (cd "$QWEN" && .venv/bin/hf download "$ED_ID" --revision "$ED_REV") >> "$LOGD/editor_download.log" 2>&1 && { ok=1; break; }; sleep 60; done
  [ "$ok" = 1 ] && [ -s "$SNAP/config.json" ]
  say "editor snapshot ready ($ED_ID @ ${ED_REV:0:8}, $(du -sh "$EDCACHE" | cut -f1))"
fi

run_edit() {  # run_edit <out> [--pairs file]
  local out=$1; shift
  (cd "$M" && HF_HUB_OFFLINE=1 "$QWEN/.venv/bin/python" -u "$PKG/methodL/run_editL.py" --repo "$M" --inputs "$PKG/heldout_inputs.jsonl" \
     --inventories "$INV" --out "$out" --editor-path "$SNAP" "$@")
}
edit_stats() {  # same rule as run_methodL_all.sh
  python3 - "$1" "${2:-0}" <<'PY'
import json, os, sys
from collections import Counter
out, gate = sys.argv[1], sys.argv[2] == "1"
res = {}
for cell in ("L-D-S", "L-D-H"):
    c = Counter(json.loads(l)["status"] for l in open(f"{out}/rewrite_{cell}.jsonl", encoding="utf-8") if l.strip())
    res[cell] = dict(c)
cost = json.load(open(f"{out}/cost.json"))
print(json.dumps(res, ensure_ascii=False), "cost", {k: cost[k] for k in ("wall_seconds_this_invocation", "editor_calls", "output_limit_reached")})
if gate:
    bad = []
    for cell, c in res.items():
        n = sum(c.values())
        need = float(os.environ.get("GATE_S" if cell == "L-D-S" else "GATE_H", "0.5")); fb = float(os.environ.get("GATE_FALLBACK", "0.3"))
        if c.get("success", 0) < need * n: bad.append(f"{cell} success {c.get('success', 0)}/{n} < {need:.0%}")
        if c.get("fallback_original", 0) > fb * n: bad.append(f"{cell} fallback_original {c.get('fallback_original', 0)}/{n} > {fb:.0%}")
    lim = float(os.environ.get("GATE_LIMIT", "0.05"))
    if cost["output_limit_reached"] > lim * max(cost["editor_calls"], 1): bad.append(f"output_limit_reached {cost['output_limit_reached']}/{cost['editor_calls']} > {lim:.0%}")
    if bad:
        print("PILOT GATE FAILED:", "; ".join(bad)); sys.exit(1)
    print("pilot gate ok")
PY
}

# ---- 4 edit pilot / 5 edit full ---------------------------------------------------------------------------------------------------------------
if [ ! -f "$EDIT/COMPLETE" ]; then
  CURRENT=edit_pilot
  [ -f "$EDIT_PILOT/COMPLETE" ] || run_edit "$EDIT_PILOT" --pairs "$PKG/heldout_pilot_pairs.txt" >> "$LOGD/edit_pilot.log" 2>&1
  if [ "${SKIP_PILOT_GATE:-0}" = 1 ]; then edit_stats "$EDIT_PILOT" 0 | tee -a "$ST"; else edit_stats "$EDIT_PILOT" 1 | tee -a "$ST"; fi
  say "edit pilot ok (120 pairs)"
  CURRENT=edit_full
  say "edit full started ($NPAIRS pairs x L-D-S + L-D-H; main run: 4,740 pairs took about 4-5 h)"
  run_edit "$EDIT" >> "$LOGD/edit_full.log" 2>&1
fi
[ -f "$EDIT/COMPLETE" ]
edit_stats "$EDIT" 0 | tee -a "$ST"
say "edit full done"
CURRENT=package_edit
mkdir -p "$W/queue_results/heldout"
if ! ls "$W"/queue_results/heldout/heldout_edit_*.tar.gz >/dev/null 2>&1; then
  OUTT=$W/queue_results/heldout/heldout_edit_$(date -u +%Y%m%d_%H%M).tar.gz
  cp "$INV" "$WORK/logs/"
  tar -czf "$OUTT" -C "$WORK" edit_L edit_L_pilot logs && tar -tzf "$OUTT" > /dev/null && (cd "$(dirname "$OUTT")" && sha256sum "$(basename "$OUTT")" > "$(basename "$OUTT").sha256")
  say "edit outputs packaged: $OUTT ($(du -h "$OUTT" | cut -f1))"
fi
if [ -d "$EDCACHE" ]; then case "$EDCACHE" in "$QWEN"/.cache/huggingface/hub/models--Qwen--Qwen3-8B) rm -rf "$EDCACHE"; say "editor cache deleted" ;; esac; fi

# ---- 6 solve addon ------------------------------------------------------------------------------------------------------------------------
CURRENT=build_addon
if [ ! -s "$W/$ADDON" ]; then
  B=$WORK/addon_build; rm -rf "$B"; mkdir -p "$B"; cp -R "$PKG/solve_addon_H/followup_rel_6lang" "$B/"
  X=$B/followup_rel_6lang/method6
  for k in $SOLVERS_ORDER; do python3 "$X/build_heldout_conditions.py" "$k" "$EDIT" --pairs-expected "$NPAIRS" > "$LOGD/build_$k.log"; done
  (cd "$X" && find . -type f ! -name SHA256SUMS | sed 's#^\./##' | sort | xargs sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS)
  tar -czf "$W/$ADDON" -C "$B" followup_rel_6lang
fi
CURRENT=addon_check   # O of the OT set == the question text the editor saw; both sets hold every pair twice
python3 - "$W/$ADDON" "$PKG/heldout_inputs.jsonl" "$NPAIRS" $SOLVERS_ORDER <<'PY'
import json, sys, tarfile
addon, inputs, npairs, solvers = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4:]
ed = {r["pair_id"]: r for r in map(json.loads, open(inputs, encoding="utf-8"))}
assert len(ed) == npairs, len(ed)
with tarfile.open(addon) as t:
    for k in solvers:
        for s in ("OT", "L"):
            rows = [json.loads(l) for l in t.extractfile(f"followup_rel_6lang/method6/inputs/{k}/{s}/method6_conditions.jsonl")]
            assert len(rows) == 2 * npairs and {r["pair_id"] for r in rows} == set(ed), (k, s, len(rows))
            if s == "OT":
                for r in rows:
                    if r["condition"] == "M_S":
                        e = ed[r["pair_id"]]
                        assert (r["question_stem"], r["options"], r["image_path"], r["image_sha256"]) == (e["question_stem"], e["options"], e["image_path"], e["image_sha256"]), (k, r["pair_id"])
print("addon check ok: OT M_S == editor input O for every pair; both sets complete for", len(solvers), "solvers")
PY
ADDON_SHA=$(sha256sum "$W/$ADDON" | cut -d' ' -f1)
sed "s#^ADDON_SHA=__ADDON_SHA__#ADDON_SHA=$ADDON_SHA#" "$PKG/queue_heldout.sh" > "$W/queue_heldout_run.sh"
grep -q "^ADDON_SHA=$ADDON_SHA" "$W/queue_heldout_run.sh"
say "solve addon built: $ADDON ($ADDON_SHA); $(tail -1 "$LOGD/build_qwen3_vl_8b.log" | cut -c1-300)"

# ---- 7 solve queue ----------------------------------------------------------------------------------------------------------------------
CURRENT=solve_queue
say "solve queue started: $SOLVERS_ORDER"
ALL_MODELS_OVERRIDE="$SOLVERS_ORDER" bash "$W/queue_heldout_run.sh" >> "$LOGD/queue.log" 2>&1 || true
say "solve queue finished: $(tail -1 "$W/QUEUE_HELDOUT_STATUS" 2>/dev/null); done marker: $(cat "$W/QUEUE_HELDOUT_DONE" 2>/dev/null)"

CURRENT=final
cp "$W/$ADDON" "$W/queue_results/heldout/" 2>/dev/null || true
V=$(cat "$W/QUEUE_HELDOUT_DONE" 2>/dev/null || echo "no done marker")
case "$V" in OK*) say "FINISHED OK ($V); packages in $W/queue_results/heldout/. Download them, check the .sha256 files, then stop the instance yourself." ;;
  *) say "FINISHED WITH FAILURES ($V); see $W/QUEUE_HELDOUT_STATUS and $W/queue_results/heldout/logs. The instance is still running (billing)."; exit 1 ;; esac
