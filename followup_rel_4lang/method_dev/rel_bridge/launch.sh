#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../../.."
export HOME="$(dirname "$PWD")" TZ=Asia/Seoul
export XDG_CACHE_HOME="$HOME/.cache" HF_HOME="$HOME/.cache/huggingface" TORCH_HOME="$HOME/.cache/torch" PIP_CACHE_DIR="$HOME/.cache/pip"
export HF_HUB_CACHE="$HF_HOME/hub" HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=90 HF_HUB_DISABLE_PROGRESS_BARS=1
export TMPDIR="$HOME/.cache/tmp" TOKENIZERS_PARALLELISM=false PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONPATH="$PWD:$PWD/01_code/src"
py="$HOME/.cache/venvs/mpr-rel-bridge/bin/python"
out="$PWD/followup_rel_4lang/method_dev/artifacts/rel_bridge_v1"
run=$(mktemp -d "$out/run_$(date '+%Y%m%d_%H%M%S')_XXXX")
printf '%s\n' "$run/console.log"
nohup setsid "$py" -Bu -m followup_rel_4lang.method_dev.rel_bridge.campaign "${1:-all}" "$run" > "$run/console.log" 2>&1 </dev/null &
pid=$!
printf '%s\n' "$pid" > "$run/controller.pid"
if [[ "${WAIT_FOR_RUN:-0}" == 1 ]]; then wait "$pid"; fi
