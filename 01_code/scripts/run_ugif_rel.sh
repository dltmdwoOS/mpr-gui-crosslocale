#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/01_code/src"
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=$XDG_CACHE_HOME/huggingface HF_HUB_CACHE=$XDG_CACHE_HOME/huggingface/hub TORCH_HOME=$XDG_CACHE_HOME/torch PIP_CACHE_DIR=$XDG_CACHE_HOME/pip
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120 HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0
export PADDLE_HOME="$XDG_CACHE_HOME/paddle" HOME=/home/jovyan/seungjae
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
umask 077
out=followup_rel_4lang/method_dev/artifacts/ugif_v1
module=followup_rel_4lang.method_dev.heldout_followup.ugif.run
stage=${1:-check}
case "$stage" in check|data|prepare|solve|all|score) ;; *) exit 2 ;; esac
mkdir -p "$out" "$XDG_CACHE_HOME/tmp"
export TMPDIR="$XDG_CACHE_HOME/tmp"
exec 9>"$out/.lock"
flock -n 9 || { echo "UGIF already running"; exit 1; }
exec > >(sed -u -E 's|https?[^[:space:]]+|[URL]|g' | tee -a "$out/$stage.log") 2>&1
trap 'echo "$(date -u) $stage exit=$?"' EXIT
run() { echo "$(date -u) $*"; .venv/bin/python -u -m "$module" "$@"; }
ocr="$XDG_CACHE_HOME/venvs/mpr-review-ocr/bin/python"
if [[ "$stage" == check || "$stage" == prepare || "$stage" == all ]]; then
    "$ocr" -c "from $module import pp,CONFIG; pp.require_versions(CONFIG['packages']['ocr'])"
    run check
fi
if [[ "$stage" == data || "$stage" == prepare || "$stage" == all ]]; then
    run data
fi
if [[ "$stage" == prepare || "$stage" == all ]]; then
    "$ocr" -u -m "$module" ocr
    run language
    run finish
fi
if [[ "$stage" == solve || "$stage" == all || "$stage" == score ]]; then
    for model in qwen3_vl_8b internvl35_4b; do
        if [[ "$stage" != score ]]; then run solve "$model"; fi
        run score "$model"
    done
fi
