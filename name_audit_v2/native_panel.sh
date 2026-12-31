#!/usr/bin/env bash
# Native full-text fallback, one model, one owned session, preserved gate failures.
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh

if [[ ${1:-} != worker ]]; then
    case "${1:-}" in
        dry) exec "$P" -B "$N/native_panel.py" internvl25_8b ;;
        probe|panel) ;;
        *) echo "use native_panel.sh dry, probe, or panel"; exit 2 ;;
    esac
    span=()
    if [[ -n ${MPR_CUTOFF:-} ]]; then
        secs=$(( $(date -d "$MPR_CUTOFF" +%s) - $(date +%s) ))
        (( secs > 300 ))
        span=(timeout --signal=TERM --kill-after=60s "${secs}s")
    fi
    out=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_series_XXXX")
    nohup setsid "${span[@]}" bash "$N/native_panel.sh" worker "$out" "$1" >"$out/console.log" 2>&1 </dev/null &
    echo "$out"
    exit
fi
dir=$2
mode=$3
model=internvl25_8b
echo "$$" > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) finished $rc"' EXIT
exec 6>"$X/run24.lock"; flock -n 6
exec 7>"$X/sequence.lock"; flock -n 7
for ed in p01 p02; do
    "$P" -B "$N/recovery.py" "$model" --edition "$ed"
done
"$P" -Bu "$N/native_panel.py" "$model"
args=("$model" --run)
[[ $mode != probe ]] || args+=(--probe)
unit=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_panel_XXXX")
echo "$(date -Iseconds) panel $model p03 full single question $unit"
bash "$N/start.sh" child "$unit" native_panel "${args[@]}" >"$unit/console.log" 2>&1
test "$(cat "$unit/exit_code")" = 0
test -s "$X/v24/panel/$model/p03/probe.json"
if [[ $mode = panel ]];then test -s "$X/v24/panel/$model/p03/complete.json";fi
