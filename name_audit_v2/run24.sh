#!/usr/bin/env bash
# A finite, resumable experiment with a single job lock. No scheduling or monitoring daemon.
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
if [[ ${1:-} != worker ]]; then
  case "${1:-}" in prep|bridge|panel|full|probe) ;; *) echo 'use prep, bridge, panel, full or probe [model]'; exit 2;; esac
  seqdir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_series_XXXX")
  limit=()
  if [[ -n ${MPR_CUTOFF:-} ]];then
    span=$(( $(date -d "$MPR_CUTOFF" +%s) - $(date +%s) ))
    (( span > 300 ))
    limit=(timeout --signal=TERM --kill-after=60s "${span}s")
  fi
  nohup setsid "${limit[@]}" bash "$N/run24.sh" worker "$seqdir" "$@" >"$seqdir/console.log" 2>&1 </dev/null &
  echo "$seqdir"
  exit
fi
shift
dir=$1; action=$2; shift 2
echo $$ > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
exec 6>"$X/run24.lock"
flock -n 6 || { echo 'already executing audit'; exit 2; }
echo "$(date -Iseconds) $action waiting for the 2.3 audit"
exec 7>"$X/sequence.lock"
flock 7
for m in qwen3_vl_8b internvl35_4b; do test -f "$X/final/$m/complete.json"; done
echo "$(date -Iseconds) 2.3 complete"
child_run(){
  local stage=$1; shift
  local child; child=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_${stage}_XXXX")
  echo "$(date -Iseconds) $stage $* $child"
  if [[ $stage = translate24 ]]; then
    (
      trap 'rc=$?; echo "$rc" > "$child/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
      exec 8>"$X/gpu.lock"; flock -n 8
      echo "$BASHPID" > "$child/worker.pid"
      source "$N/mlx_runtime.sh"
      RUN=$child "$P" -Bu "$N/translate24.py" --run
    ) >"$child/console.log" 2>&1
  else
    bash "$N/start.sh" child "$child" "$stage" "$@" >"$child/console.log" 2>&1
  fi
  test "$(cat "$child/exit_code")" = 0
}
if [[ $action = full || $action = prep ]]; then
  "$P" "$N/translate24.py"
  if [[ ! -s $N/reviewed/translation_receipt.json ]]; then child_run translate24; fi
  "$P" "$N/translate24.py" --check
  "$P" "$N/compile24.py"
  "$P" "$N/plan24.py"
  "$P" "$N/test_revision.py"
  for m in qwen3_vl_8b internvl35_4b qwen3_vl_4b internvl35_8b internvl25_8b uitars_15_7b minicpm_v45; do
    "$P" "$N/panel.py" "$m" --reviewed
  done
  echo "$(date -Iseconds) completed dry-run"
fi
if [[ $action = full || $action = bridge ]]; then
  for m in qwen3_vl_8b internvl35_4b; do
    child_run bridge24 "$m" --run
    test -s "$X/v24/final/bridge/$m/complete.json"
  done
fi
if [[ $action = panel || $action = full || $action = probe ]]; then
  if (( $# == 0 )); then
    set -- qwen3_vl_8b internvl35_4b qwen3_vl_4b internvl35_8b internvl25_8b uitars_15_7b minicpm_v45
  fi
  for m in "$@"; do
    edition=$("$P" "$N/recovery.py" "$m" --choice)
    if [[ -s $X/v24/panel/$m/$edition/complete.json ]];then
      "$P" -B - "$m" "$edition" <<'PY'
import sys
from panel_replay import prepare,unpack
from plan24 import TARGET,OUT
from base import now
m,ed=sys.argv[1:]
print(now(),'revalidated, no model loaded',m,ed,len(unpack(prepare(m,TARGET,OUT),TARGET/m/ed)))
PY
      continue
    fi
    if [[ "$edition" = p03 ]];then
      echo "$(date -Iseconds) no cross-question language cache permitted, use bash name_audit_v2/native_panel.sh panel"
      exit 3
    elif [[ "$edition" != p01 ]];then
      echo "$(date -Iseconds) prior equivalence gate failed, use recover_panel.sh panel $m"
      exit 3
    fi
    "$P" "$N/panel.py" "$m" --reviewed
    if [[ ! -s $X/v24/panel/$m/p01/complete.json ]]; then
      HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_PROGRESS_BARS=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
        "$P" "$N/panel_weights.py" "$m" --fetch
    fi
    if [[ $action = probe ]]; then
      child_run panel "$m" --run --reviewed --probe
      test -s "$X/v24/panel/$m/p01/probe.json"
    else
      child_run panel "$m" --run --reviewed
      test -s "$X/v24/panel/$m/p01/complete.json"
      if [[ $m = uitars_15_7b && ${MPR_RECLAIM_NEW_UITARS:-0} = 1 ]]; then "$P" "$N/reclaim.py" "$m" --release; fi
    fi
  done
fi
