#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
artifacts="$repo/followup_rel_4lang/method_dev/artifacts"
bundle="${MPR_QGO_BUNDLE:-$artifacts/mpr_gui_6x6_4090_transfer_smoke/example_extracted_bundle}"
python="${PYTHON_BIN:-$repo/.venv/bin/python}"
stage="${1:---run}"
case "$stage" in
  --plan|--smoke|--run) default_out="$artifacts/qgo_mpr_gui_v1" ;;
  --mock) default_out="$artifacts/qgo_mpr_gui_mock_v1" ;;
  --pilot|--pilot-plan) default_out="$artifacts/qgo_mpr_gui_pilot24_v1" ;;
  --pilot-mock) default_out="$artifacts/qgo_mpr_gui_pilot24_mock_v1" ;;
  *) echo "Usage: $0 [--plan|--mock|--smoke|--run|--pilot-plan|--pilot-mock|--pilot]" >&2; exit 2 ;;
esac
out="${MPR_QGO_OUT:-$default_out}"
cd "$repo"
mkdir -p "$out"
out="$(cd "$out" && pwd -P)"
exec 9>"$out/.run.lock"
flock -n 9 || { echo "QGO evaluation already running at $out" >&2; exit 1; }
exec > >(tee -a "$out/run.log") 2>&1

export XDG_CACHE_HOME="${MPR_CACHE_ROOT:-/home/jovyan/seungjae/.cache}"
export HF_HOME="$XDG_CACHE_HOME/huggingface" HF_HUB_CACHE="$XDG_CACHE_HOME/huggingface/hub"
export TORCH_HOME="$XDG_CACHE_HOME/torch" PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 NUMEXPR_NUM_THREADS=3
export PYTHONPATH="$repo/01_code/src:$repo" PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0

if [[ "$stage" == --pilot* ]]; then
  source_run="${MPR_QGO_SOURCE_OUT:-$artifacts/qgo_mpr_gui_v1}"
  pilot_stage="${stage#--pilot-}"
  if [[ "$stage" == --pilot ]]; then
    pilot_stage=run
    exec 8>"$source_run/.run.lock"
    flock -n 8 || { echo "The full QGO run is still active at $source_run" >&2; exit 1; }
  fi
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.qgo_pilot "$pilot_stage" \
    --source "$source_run" --bundle "$bundle" --out "$out"
  exit 0
fi

"$python" -u -m followup_rel_4lang.method_dev.heldout_followup.qgo_baseline "${stage#--}" \
  --bundle "$bundle" --out "$out" --max-new-tokens "${MPR_QGO_MAX_NEW_TOKENS:-4096}"
