#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
workspace="$(dirname "$repo")"
artifacts="$repo/followup_rel_4lang/method_dev/artifacts"
stage="${1:-}"
case "$stage" in
  preprocess|inference|eta) ;;
  *) echo "Usage: $0 {preprocess|inference|eta} [--mock]" >&2; exit 2 ;;
esac
shift
name=rel_additional_v1
if [[ "${1:-}" == --mock ]]; then name=rel_additional_mock_v3; fi
out="${MPR_REL_ADDITIONAL_OUT:-$artifacts/$name}"
mkdir -p "$out"
out="$(cd "$out" && pwd -P)"
if [[ "$out" != "$workspace/"* ]]; then
  echo "The experiment output must stay under $workspace" >&2
  exit 2
fi
cd "$repo"
exec 9>"$out/.run.lock"
if [[ "$stage" != eta ]]; then exec >>"$out/$stage.log" 2>&1; fi
if [[ "$stage" == inference ]]; then
  echo "$(date -u +%FT%TZ) Waiting for any active preprocessing"
  flock 9
else
  flock -n 9 || { echo "Another stage is active at $out" >&2; exit 1; }
fi
export XDG_CACHE_HOME="$workspace/.cache"
export HF_HOME="$XDG_CACHE_HOME/huggingface" HF_HUB_CACHE="$XDG_CACHE_HOME/huggingface/hub"
export TORCH_HOME="$XDG_CACHE_HOME/torch" PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 NUMEXPR_NUM_THREADS=3
export PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$repo/01_code/src:$repo"
echo "$(date -u +%FT%TZ) Starting $stage"
exec "${PYTHON_BIN:-$repo/.venv/bin/python}" -u -m followup_rel_4lang.method_dev.heldout_followup.additional "$stage" "$out" "$@"
