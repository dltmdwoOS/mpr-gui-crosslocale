#!/usr/bin/env bash
# Finite recovery for a model whose original equivalence gate failed.
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
case "$1" in
  dry)
     test "$("$P" "$N/recovery.py" "$2" --choice)" = p02
     exec "$P" -Bu "$N/panel.py" "$2" --edition p02 --limit 1 --reviewed;;
  worker) shift;dir="$1";shift;;
  panel|probe)
     test "$#" = 2
     dir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_series_XXXX")
     limit=()
     if [[ -n ${MPR_CUTOFF:-} ]];then
       span=$(( $(date -d "$MPR_CUTOFF" +%s) - $(date +%s) ))
       (( span > 300 ))
       limit=(timeout --signal=TERM --kill-after=60s "${span}s")
     fi
     nohup setsid "${limit[@]}" bash "$N/recover_panel.sh" worker "$dir" "$@" >"$dir/console.log" 2>&1 </dev/null &
     echo "$dir"
     exit;;
  *) echo 'recover_panel.sh [dry|panel|probe] MODEL';exit 2;;
esac
action="$1"
model="$2"
echo "$$" > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
exec 6>"$X/run24.lock";flock -n 6
exec 7>"$X/sequence.lock";flock -n 7
test "$("$P" "$N/recovery.py" "$model" --choice)" = p02
"$P" -Bu "$N/recovery.py" "$model"
args=("$model" --edition p02 --limit 1 --reviewed)
"$P" -Bu "$N/panel.py" "${args[@]}"
unit=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_panel_XXXX")
echo "$(date -Iseconds) panel $model p02 --limit 1 $unit"
if [[ "$action" = probe ]]; then args+=(--probe);fi
if ! bash "$N/start.sh" child "$unit" panel "${args[@]}" --run >"$unit/console.log" 2>&1; then
    if [[ -s "$X/v24/panel/$model/p02/probe.json" && ! -s "$X/v24/panel/$model/p02/complete.json" ]];then
        "$P" "$N/recovery.py" "$model" --edition p02
    fi
    echo "$(date -Iseconds) stopped $unit"
    exit 1
fi
test "$(cat "$unit/exit_code")" = 0
test -s "$X/v24/panel/$model/p02/probe.json"
if [[ "$action" = panel ]];then test -s "$X/v24/panel/$model/p02/complete.json";fi
