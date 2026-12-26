#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
workspace="$(dirname "$repo")"
artifacts="$repo/followup_rel_4lang/method_dev/artifacts"
python="${PYTHON_BIN:-$repo/.venv/bin/python}"
stage="${1:---run}"
case "$stage" in
  --run|--plan|--stop) default_out="$artifacts/rel_thinking_b3_b4_v1" ;;
  --mock) default_out="$artifacts/rel_thinking_b3_b4_mock_v1" ;;
  *) echo "Usage: $0 [--run|--plan|--mock|--stop]" >&2; exit 2 ;;
esac
out="${MPR_REL_FOLLOWUP_OUT:-$default_out}"
mkdir -p "$out"
out="$(cd "$out" && pwd -P)"
cd "$repo"
exec 9>"$out/.run.lock"
if [[ "$stage" == --stop ]]; then
  if flock -n 9; then echo "No active follow-up at $out"; exit 0; fi
  pid="$(cat "$out/run.pid")"
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || { echo "Invalid launcher PID" >&2; exit 1; }
  if ! ps -u "$(id -u)" -o pid= | awk -v pid="$pid" '$1 == pid { found = 1 } END { exit !found }' ||
     [[ "$(readlink "/proc/$pid/fd/9")" != "$out/.run.lock" ]]; then
    echo "Unable to verify the active launcher for $out" >&2
    exit 1
  fi
  kill -TERM "$pid"
  echo "Requested a stop for launcher $pid at $out"
  exit 0
fi
exec >>"$out/run.log" 2>&1
flock -n 9 || { echo "This follow-up is already active: $out" >&2; exit 1; }

export XDG_CACHE_HOME="$workspace/.cache"
export HF_HOME="$XDG_CACHE_HOME/huggingface" HF_HUB_CACHE="$XDG_CACHE_HOME/huggingface/hub"
export TORCH_HOME="$XDG_CACHE_HOME/torch" PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 NUMEXPR_NUM_THREADS=3
export PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$repo/01_code/src:$repo"

module=followup_rel_4lang.method_dev.heldout_followup.overnight
child=
stop() {
  if [[ -n "$child" ]]; then
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
  fi
  echo "$(date -u +%FT%TZ) Interrupted. Rerun the same command to resume committed batches."
  exit 143
}
trap stop TERM INT
launch() {
  echo "$(date -u +%FT%TZ) Starting $1"
  "$python" -u -m "$module" "$1" "$out" "${mode[@]}" &
  child=$!
  if wait "$child"; then
    child=
  else
    local result=$?
    child=
    echo "$(date -u +%FT%TZ) $1 exited with status $result. Saved batches can be resumed."
    exit "$result"
  fi
}

mode=()
if [[ "$stage" == --mock ]]; then mode=(--mock); fi
if [[ "$stage" == --run ]]; then
  exec 8>"$artifacts/qgo_mpr_gui_pilot24_v1/.run.lock"
  flock -n 8 || { echo "The original Thinking run is still active" >&2; exit 1; }
  echo "$$" > "$out/run.pid"
fi
launch plan
if [[ "$stage" == --plan ]]; then exit 0; fi
launch thinking
launch instruct
launch finish
echo "$(date -u +%FT%TZ) All requested conditions completed"
