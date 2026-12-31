#!/usr/bin/env bash
# One finite, exclusive supplemental replay. No model is released by this script.
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
if [[ ${1:-} != worker ]];then
  case "${1:-}" in all|stem|four|edit|qa) ;; *) echo 'use all, stem, four, edit or qa'; exit 2;;esac
  dir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_extra_XXXX")
  nohup setsid bash "$N/extras.sh" worker "$dir" "$1" >"$dir/console.log" 2>&1 </dev/null &
  echo "$dir"
  exit
fi
dir=$2;mode=$3
echo "$$" > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
echo "$(date -Iseconds) $mode"
exec 6>"$X/run24.lock"
flock -n 6
exec 7>"$X/sequence.lock"
flock -n 7
test -s "$N/reviewed/primary/rerun_plan.json"
fetch(){
  HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_PROGRESS_BARS=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
    "$P" -Bu "$N/$1.py" --fetch
}
run_child(){
  local step="$1"; shift
  local unit; unit=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_${step}_XXXX")
  echo "$(date -Iseconds) $step $* $unit"
  bash "$N/start.sh" child "$unit" "$step" "$@" --run >"$unit/console.log" 2>&1
  test "$(cat "$unit/exit_code")" = 0
}
if [[ $mode == all || $mode == stem ]];then
  "$P" "$N/stem_replay.py" --prep
  if [[ ! -s $X/v24/supplement112/qwen3_vl_8b/p01/complete.json ]];then run_child stem_replay; fi
  "$P" "$N/stem_replay.py" --score
fi
if [[ $mode == all || $mode == four ]];then
  "$P" "$N/four25.py" --prep
  if [[ ! -s $X/v24/four25/qwen25_vl_7b/p01/complete.json ]];then
    fetch four25
    run_child four25
  fi
  "$P" "$N/four25.py" --score
  "$P" "$N/legacy_frames.py" qwen25_vl_7b
fi
if [[ $mode == all || $mode == edit ]];then
  "$P" "$N/precision_audit.py" --prep
  "$P" "$N/legacy_translation.py" --prep
  if [[ ! -s $X/v24/precision/translation/complete.json ]];then run_child precision_audit;fi
  "$P" "$N/precision_audit.py" --recover
  if [[ ! -s $X/v24/old_search/lm/complete.json ]];then
    fetch legacy_translation
    run_child legacy_translation
  fi
  "$P" "$N/legacy_translation.py" --recover
fi
if [[ $mode == all || $mode == qa ]];then
  for model in qwen3_vl_8b qwen3_vl_4b;do
    "$P" "$N/development_replay.py" "$model" --prep
    if [[ ! -s $X/v24/extra_$model/$model/p01/complete.json ]];then
      HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_PROGRESS_BARS=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
        "$P" "$N/panel_weights.py" "$model" --fetch
      run_child development_replay "$model"
    fi
    "$P" "$N/development_replay.py" "$model" --score
  done
fi
