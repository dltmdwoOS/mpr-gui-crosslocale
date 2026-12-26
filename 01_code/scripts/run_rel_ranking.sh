#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/01_code/src"
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=$XDG_CACHE_HOME/huggingface HF_HUB_CACHE=$XDG_CACHE_HOME/huggingface/hub TORCH_HOME=$XDG_CACHE_HOME/torch PIP_CACHE_DIR=$XDG_CACHE_HOME/pip
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
root=followup_rel_4lang/method_dev/artifacts
case ${1:-cpu} in
    cpu) args=(); out="$root/ranking_dev_v2" ;;
    cross) export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0; args=(--cross); out="$root/ranking_cross_v1" ;;
    *) echo "Expected cpu or cross" >&2; exit 2 ;;
esac
mkdir -p "$out"
exec 9>"$out/.lock"
flock -n 9 || exit 1
.venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.ranking_dev "${args[@]}" 2>&1 | sed -u -E 's|https?[^[:space:]]+|[URL]|g' | tee -a "$out/run.log"
