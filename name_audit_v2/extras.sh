#!/usr/bin/env bash
# One finite, exclusive supplemental replay. No model is released by this script.
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
if [[ ${1:-} != worker ]];then
  case "${1:-}" in
    all|stem|four|edit|qa|bf|qa4|legacy|qa8) ;;
    short)
      test "$#" = 3
      export MPR_AFTER_RUN="$2" MPR_CUTOFF="$3"
      [[ "$MPR_AFTER_RUN" =~ ^[0-9]{8}T[0-9]{6}_panel_[[:alnum:]]{4}$ ]]
      [[ "$MPR_CUTOFF" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+09:00$ ]]
      test -f "$X/$MPR_AFTER_RUN/run.json"
      ;;
    *) echo 'use all, stem, four, edit, qa or short PANEL_RUN CUTOFF_KST'; exit 2;;
  esac
  dir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_extra_XXXX")
  launch=()
  if [[ ${MPR_CUTOFF:-} != '' ]];then
    span=$(( $(date -d "$MPR_CUTOFF" +%s) - $(date +%s) ))
    (( span > 300 ))
    launch=(timeout --signal=TERM --kill-after=60s "${span}s")
  fi
  nohup setsid "${launch[@]}" bash "$N/extras.sh" worker "$dir" "$1" >"$dir/console.log" 2>&1 </dev/null &
  echo "$dir"
  exit
fi
dir=$2;mode=$3
echo "$$" > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
echo "$(date -Iseconds) $mode"
exec 6>"$X/run24.lock"
if [[ "$mode" = short ]];then
  echo "$(date -Iseconds) waiting on $MPR_AFTER_RUN until $MPR_CUTOFF"
  exec 5>"$X/audit_short_queue.lock"
  flock -n 5
  flock 6
  test "$(cat "$X/$MPR_AFTER_RUN/exit_code")" = 0
  "$P" -Bu - "$MPR_AFTER_RUN" <<'PY'
from base import X,read,filehash,now
import sys
d=X/'v24/panel/internvl35_8b/p01'
e=read(d/'complete.json')
assert e['run']==sys.argv[1] and e['status']=='DONE' and e['gate']['pass_gate']and e['n']==55372
assert filehash(d/'predictions.sqlite')==e['sha'] and filehash(d/'contract.json')==e['contract_sha']
print(now(),'previous model closed',e['run'],e['n'])
PY
else
  flock -n 6
fi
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
  bash "$N/start.sh" child "$unit" "$step" "$@" --run >"$unit/console.log" 2>&1 || return $?
  test "$(cat "$unit/exit_code")" = 0
}
run_supplement(){
  local suite="$1" solver="$2" module="$3" selected saved
  shift 3
  "$P" -Bu "$N/portable.py" "$suite" --pack --images
  saved="$X/v24/$suite/$solver"
  selected=$("$P" -Bu "$N/supplement_gate.py" "$suite" --choice | tail -n 1)
  if [[ "$selected" = p01 && ! -s "$saved/p01/complete.json" ]];then
    if ! run_child "$module" "$@";then
      selected=$("$P" -Bu "$N/supplement_gate.py" "$suite" --choice | tail -n 1)
      test "$selected" = p02
    fi
  fi
  if [[ "$selected" = p02 && ! -s "$saved/p02/complete.json" ]];then
    "$P" -Bu "$N/supplement_gate.py" "$suite"
    if ! run_child supplement_gate "$suite"; then
      "$P" -Bu "$N/supplement_gate.py" "$suite" --choice
      return 1
    fi
  fi
  test -s "$saved/$selected/complete.json"
  "$P" -Bu "$N/$module.py" "$@" --score --edition "$selected"
}
stem(){
  "$P" "$N/stem_replay.py" --prep
  run_supplement supplement112 qwen3_vl_8b stem_replay
}
four(){
  "$P" "$N/four25.py" --prep
  if [[ ! -s $X/v24/four25/qwen25_vl_7b/p01/complete.json && ! -s $X/v24/four25/qwen25_vl_7b/p02/complete.json ]];then
    fetch four25
  fi
  run_supplement four25 qwen25_vl_7b four25
  "$P" "$N/legacy_frames.py" qwen25_vl_7b
}
bf(){
  "$P" "$N/precision_audit.py" --prep
  if [[ ! -s $X/v24/precision/translation/complete.json ]];then run_child precision_audit;fi
  "$P" "$N/precision_audit.py" --recover
}
legacy(){
  "$P" "$N/legacy_translation.py" --prep
  if [[ ! -s $X/v24/old_search/lm/complete.json ]];then
    fetch legacy_translation
    run_child legacy_translation
  fi
  "$P" "$N/legacy_translation.py" --recover
}
qa(){
    local model="$1"
    "$P" "$N/development_replay.py" "$model" --prep
    if [[ ! -s $X/v24/extra_$model/$model/p01/complete.json && ! -s $X/v24/extra_$model/$model/p02/complete.json ]];then
      HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_PROGRESS_BARS=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
        "$P" "$N/panel_weights.py" "$model" --fetch
    fi
    run_supplement "extra_$model" "$model" development_replay "$model"
}
case "$mode" in
  short) steps=(stem bf qa4 four legacy qa8);;
  all) steps=(stem four bf legacy qa8 qa4);;
  edit) steps=(bf legacy);;
  qa) steps=(qa8 qa4);;
  stem|four|bf|qa8|qa4|legacy) steps=("$mode");;
  *) exit 2;;
esac
for step in "${steps[@]}";do
  echo "$(date -Iseconds) start $step"
  case "$step" in
    qa4) qa qwen3_vl_4b;;
    qa8) qa qwen3_vl_8b;;
    *) "$step";;
  esac
  echo "$(date -Iseconds) verified $step" | tee -a "$dir/stages.log"
done
