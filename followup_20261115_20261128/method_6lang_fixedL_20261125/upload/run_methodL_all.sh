#!/usr/bin/env bash
# Fixed-editor method rerun (decided 2026-11-25) on ONE fresh Vast.ai RTX 4090, end to end:
#   0 guards + upload check            1 Qwen repo (mpr-gui-crosslocale @6664400) + venv (queue_6x6.sh ensure_venv qwen) + 4-language images (data_bundle)
#   1b MiniCPM repo (+ sixbysix MiniCPM patch) + venv  (before the long edit, so bootstrap failures show early)
#   2 method repo (@533633c)           3 Qwen/Qwen3-8B @47719a24 download (the dev fixed "L" editor)
#   4 edit pilot (120 pairs) + gate    5 edit full (4,740 pairs, cells L-D-S + L-D-H, ONE shared editor) -> packaged at once WITH the per-call cache;
#                                        then the Qwen3-8B cache is deleted
#   6 solve addon with inputs for all 7 solvers (build_methodL_conditions.py) -> methodL_solve_addon_20261125.tar.gz (+ SHA256SUMS)
#   8 solve queue for 7 models (queue_methodL.sh, unchanged gates; mpr-ivl is built there)
# The instance is NOT stopped: stop/destroy it yourself after downloading /workspace/queue_results/methodL/ and checking the sha256 files.
# Rent: RTX 4090, on-demand (not interruptible), Ubuntu 24.04 image with python3 = 3.12, disk >= 120 GB.
# OCR is NOT run: inventories6_B.jsonl = the PP-OCRv5 inventories of the 11/19 self-edit run on server B (948 images), reused for all solvers.
# Usage (tmux, in /workspace, all upload files next to this script):  bash run_methodL_all.sh --plan  |  bash run_methodL_all.sh
# Rerun = resume (every step checks what is already done). Status: /workspace/METHODL_ALL_STATUS. The instance is NOT stopped.
# Server text files (AGENTS.md / CLAUDE.md) are not read. Env: MIN_FREE_GB (100, checked only before the first install), SKIP_PILOT_GATE=1 (never by default),
#   GATE_S (0.5), GATE_H (0.5), GATE_FALLBACK (0.3), GATE_LIMIT (0.05) = pilot gate thresholds.
set -Eeuo pipefail
W="${W:-/workspace}"; cd "$W"
ST=$W/METHODL_ALL_STATUS; WORK=$W/methodL_work; LOGD=$WORK/logs; mkdir -p "$LOGD"
say() { echo "$(date -u +%FT%TZ) methodL: $*" | tee -a "$ST"; }
trap 'say "FAILED at ${CURRENT:-?} (exit $?) - see $LOGD"' ERR
REPO_URL=https://github.com/dltmdwoOS/mpr-gui-crosslocale.git
QBRANCH=followup-rel-4lang-inference; QCOMMIT=666440011f538cd9336794c9965429de640843c3
MBRANCH=method-selective-alignment-dev; MCOMMIT=533633c4d059b04da17bad473b4758575d55e7c5
QWEN=$W/mpr-gui-crosslocale; MC=$W/mpr-minicpm; M=$W/mpr-method; AD=$W/sixbysix_addon
ED_ID=Qwen/Qwen3-8B; ED_REV=47719a242beab8f9aecc40ce3928b034dd5dd559
PKG=$WORK/package; EDIT=$WORK/edit_L; EDIT_PILOT=$WORK/edit_L_pilot
ADDON=methodL_solve_addon_20261125.tar.gz
SOLVERS_ORDER="qwen3_vl_8b qwen3_vl_4b uitars_15_7b internvl35_8b internvl25_8b internvl35_4b minicpm_v45"   # MiniCPM last: its venv is new (risk of an env-check stop)
UPLOAD_SUMS=UPLOAD_SHA256SUMS   # sha256 of every upload file (written by the local build)

if [ "${1:-}" = "--plan" ]; then sed -n '2,12p' "$0"; echo "upload files:"; cat "$W/$UPLOAD_SUMS" 2>/dev/null || echo "(missing $UPLOAD_SUMS)"; exit 0; fi

CURRENT=guards
if pgrep -f '^(/bin/)?(ba)?sh .*(queue_[A-Za-z0-9_]+\.sh|run_all_overnight\.sh)' >/dev/null; then say "another queue is running - not starting"; exit 1; fi
U=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -dc 0-9); [ "${U:-99999}" -lt 1500 ] || { say "GPU busy (${U} MiB)"; exit 1; }
nvidia-smi --query-gpu=name --format=csv,noheader | grep -q 4090 || { say "GPU is not an RTX 4090"; exit 1; }
export PIP_NO_CACHE_DIR=1
F=$(df -BG --output=avail "$W" | tail -1 | tr -dc 0-9)
if [ ! -x "$QWEN/.venv/bin/python" ]; then [ "$F" -ge "${MIN_FREE_GB:-100}" ] || { say "only ${F} GB free (< ${MIN_FREE_GB:-100}) before the first install"; exit 1; }; fi
CURRENT=upload_check
(cd "$W" && sha256sum -c --quiet "$UPLOAD_SUMS")
say "start; uploads verified; ${F} GB free"
rm -rf "$PKG"; mkdir -p "$PKG"; tar -xzf "$W/methodL_package_20261125.tar.gz" -C "$PKG"; (cd "$PKG" && sha256sum -c --quiet SHA256SUMS)
[ -d "$AD" ] || tar -xzf "$W/sixbysix_addon_20261114.tar.gz" -C "$W"; (cd "$AD" && sha256sum -c --quiet SHA256SUMS)

clone_at() {  # clone_at <dir> <branch> <commit>
  local d=$1 b=$2 c=$3
  if [ ! -d "$d/.git" ]; then
    for i in 1 2 3 4 5; do rm -rf "$d"; GIT_TERMINAL_PROMPT=0 git clone -q --branch "$b" "$REPO_URL" "$d" && break; [ "$i" = 5 ] && return 1; sleep 30; done
    (cd "$d" && git checkout -q -f "$c")
  fi
  (cd "$d" && git cat-file -e "$c^{commit}")
}

pin_keys() {  # cwd = repo: the 8 packages env_check_method6.py compares must equal the earlier runs' contracts (all 7 contracts hold the same values)
  .venv/bin/python - <<'PY' || .venv/bin/python -m pip install -q accelerate==1.15.0 qwen-vl-utils==0.0.14 timm==1.0.31 protobuf==6.33.6 sentencepiece==0.2.0
import importlib.metadata as md
want = {"torch": "2.9.1+cu130", "transformers": "4.57.6", "accelerate": "1.15.0", "qwen-vl-utils": "0.0.14", "torchvision": "0.24.1+cu130",
        "timm": "1.0.31", "protobuf": "6.33.6", "sentencepiece": "0.2.0"}
bad = {k: (md.version(k), v) for k, v in want.items() if md.version(k) != v}
print("key packages", "ok" if not bad else bad); raise SystemExit(1 if bad else 0)
PY
  .venv/bin/python - <<'PY'
import importlib.metadata as md
want = {"torch": "2.9.1+cu130", "transformers": "4.57.6", "accelerate": "1.15.0", "qwen-vl-utils": "0.0.14", "torchvision": "0.24.1+cu130",
        "timm": "1.0.31", "protobuf": "6.33.6", "sentencepiece": "0.2.0"}
bad = {k: (md.version(k), v) for k, v in want.items() if md.version(k) != v}
assert not bad, f"key package versions differ from the earlier runs: {bad}"
PY
}

# ---- 1 Qwen repo + venv ---------------------------------------------------------------------------------------------------------
CURRENT=qwen_repo
clone_at "$QWEN" "$QBRANCH" "$QCOMMIT"
(cd "$QWEN" && [ "$(git rev-parse HEAD)" = "$QCOMMIT" ])
(cd "$QWEN" && W="$W" bash "$W/queue_6x6.sh" --fn ensure_venv qwen && pin_keys) >> "$LOGD/qwen_venv.log" 2>&1
say "Qwen repo at ${QCOMMIT:0:7} + venv ok ($("$QWEN/.venv/bin/python" -c 'import torch,transformers;print(torch.__version__,transformers.__version__)'))"
CURRENT=images_4lang   # same commands as queue_methodL.sh ensure_data; the solve queue later copies these images into the other repos
if [ ! -f "$WORK/.images4_ok" ]; then
  (cd "$QWEN" && .venv/bin/python followup_rel_4lang/data_bundle.py unpack && for i in 1 2 3 4 5 6; do .venv/bin/python followup_rel_4lang/data_bundle.py fetch-images --workers 2 && break; [ "$i" = 6 ] && exit 1; sleep $((60*i)); done) >> "$LOGD/images_4lang.log" 2>&1
  touch "$WORK/.images4_ok"
fi
say "4-language images ready ($(find "$QWEN/followup_rel_4lang/assets" -type f | wc -l) files)"

# ---- 1b MiniCPM repo + venv (early) ---------------------------------------------------------------------------------------------------
CURRENT=minicpm_repo
if [ ! -d "$MC/.git" ]; then clone_at "$MC" "$QBRANCH" "$QCOMMIT"; FRESH_MC=1; else FRESH_MC=0; fi
(cd "$MC" && FRESH=$FRESH_MC W="$W" bash "$W/queue_6x6.sh" --fn ensure_commit_and_patches mc && W="$W" bash "$W/queue_6x6.sh" --fn ensure_venv mc && pin_keys) >> "$LOGD/minicpm_setup.log" 2>&1
say "MiniCPM repo + venv ok"

# ---- 2 method repo -------------------------------------------------------------------------------------------------------------------
CURRENT=method_repo
clone_at "$M" "$MBRANCH" "$MCOMMIT"
(cd "$M" && git checkout -q "$MCOMMIT" && [ "$(git rev-parse HEAD)" = "$MCOMMIT" ] && [ -z "$(git status --porcelain --untracked-files=no)" ])
say "method repo at ${MCOMMIT:0:7}, clean"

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
  (cd "$M" && HF_HUB_OFFLINE=1 "$QWEN/.venv/bin/python" -u "$PKG/methodL/run_editL.py" --repo "$M" --inputs "$PKG/method6_inputs.jsonl" \
     --inventories "$PKG/inventories6_B.jsonl" --out "$out" --editor-path "$SNAP" "$@")
}
edit_stats() {  # edit_stats <out> [1=gate] -> status counts per cell; with gate: exit 1 unless success >= 50% and fallback_original <= 30% in BOTH cells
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

# ---- 4 edit pilot ----------------------------------------------------------------------------------------------------------------------
if [ ! -f "$EDIT/COMPLETE" ]; then
  CURRENT=edit_pilot
  [ -f "$EDIT_PILOT/COMPLETE" ] || run_edit "$EDIT_PILOT" --pairs "$PKG/pilot_pairs.txt" >> "$LOGD/edit_pilot.log" 2>&1
  if [ "${SKIP_PILOT_GATE:-0}" = 1 ]; then edit_stats "$EDIT_PILOT" 0 | tee -a "$ST"; else edit_stats "$EDIT_PILOT" 1 | tee -a "$ST"; fi
  say "edit pilot ok (120 pairs)"
  # ---- 5 edit full -------------------------------------------------------------------------------------------------------------------
  CURRENT=edit_full
  say "edit full started (4,740 pairs x L-D-S + L-D-H; est. 3-5 h, not measured on a 4090 for Qwen3-8B)"
  run_edit "$EDIT" >> "$LOGD/edit_full.log" 2>&1     # resumable: rerunning the script continues from the per-call cache and the written rows
fi
[ -f "$EDIT/COMPLETE" ]
edit_stats "$EDIT" 0 | tee -a "$ST"
say "edit full done"
CURRENT=package_edit
mkdir -p "$W/queue_results/methodL"
if ! ls "$W"/queue_results/methodL/methodL_edit_*.tar.gz >/dev/null 2>&1; then
  OUTT=$W/queue_results/methodL/methodL_edit_$(date -u +%Y%m%d_%H%M).tar.gz   # includes cache/ = every editor call (prompt, raw output, timing)
  tar -czf "$OUTT" -C "$WORK" edit_L edit_L_pilot logs && tar -tzf "$OUTT" > /dev/null && (cd "$(dirname "$OUTT")" && sha256sum "$(basename "$OUTT")" > "$(basename "$OUTT").sha256")
  say "edit outputs packaged: $OUTT ($(du -h "$OUTT" | cut -f1))"
fi
if [ -d "$EDCACHE" ]; then case "$EDCACHE" in "$QWEN"/.cache/huggingface/hub/models--Qwen--Qwen3-8B) rm -rf "$EDCACHE"; say "editor cache deleted" ;; esac; fi

# ---- 6 solve addon with inputs for all solvers ------------------------------------------------------------------------------------------
CURRENT=build_addon
if [ ! -s "$W/$ADDON" ]; then
  B=$WORK/addon_build; rm -rf "$B"; mkdir -p "$B"; cp -R "$PKG/solve_addon_L/followup_rel_6lang" "$B/"
  X=$B/followup_rel_6lang/method6
  for k in $SOLVERS_ORDER; do python3 "$X/build_methodL_conditions.py" "$k" "$EDIT" --pairs-expected 4740 > "$LOGD/build_$k.log"; done
  (cd "$X" && find . -type f ! -name SHA256SUMS | sed 's#^\./##' | sort | xargs sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS)
  tar -czf "$W/$ADDON" -C "$B" followup_rel_6lang
fi
ADDON_SHA=$(sha256sum "$W/$ADDON" | cut -d' ' -f1)
sed "s#^ADDON_SHA=__ADDON_SHA__#ADDON_SHA=$ADDON_SHA#" "$PKG/queue_methodL.sh" > "$W/queue_methodL_run.sh"
grep -q "^ADDON_SHA=$ADDON_SHA" "$W/queue_methodL_run.sh"
ADDON_PATH_FOR_RESULTS="$W/$ADDON"
say "solve addon built: $ADDON ($ADDON_SHA); inputs: $(for k in $SOLVERS_ORDER; do python3 -c "import json;l=json.load(open('$WORK/addon_build/followup_rel_6lang/method6/inputs/$k/method6_lock.json'));print('$k',l['rows'],end='; ')"; done)"


# ---- 8 solve queue -------------------------------------------------------------------------------------------------------------------
CURRENT=solve_queue
say "solve queue started: $SOLVERS_ORDER"
ALL_MODELS_OVERRIDE="$SOLVERS_ORDER" bash "$W/queue_methodL_run.sh" >> "$LOGD/queue.log" 2>&1 || true
say "solve queue finished: $(tail -1 "$W/QUEUE_METHODL_STATUS" 2>/dev/null); done marker: $(cat "$W/QUEUE_METHODL_DONE" 2>/dev/null)"

# ---- 9 final verdict -------------------------------------------------------------------------------------------------------------------
CURRENT=final
cp "$ADDON_PATH_FOR_RESULTS" "$W/queue_results/methodL/" 2>/dev/null || true
V=$(cat "$W/QUEUE_METHODL_DONE" 2>/dev/null || echo "no done marker")
case "$V" in OK*) say "FINISHED OK ($V); packages in $W/queue_results/methodL/. Download them, check the .sha256 files, then stop the instance yourself." ;;
  *) say "FINISHED WITH FAILURES ($V); see $W/QUEUE_METHODL_STATUS and $W/queue_results/methodL/logs. The instance is still running (billing)."; exit 1 ;; esac
