#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
export R_DATATABLE_NUM_THREADS=1 RCPP_PARALLEL_NUM_THREADS=1 READR_NUM_THREADS=1 MC_CORES=1
if (( $# > 0 )) && [[ $1 == worker ]]; then
  dir=$2
  echo "$$" > "$dir/pid"
  trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
  nice -n 15 "$P" -Bu "$N/refit_tail.py" "$dir" "$3"
  exit
fi
dir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_refit_tail_XXXX")
head_path=$(cat "$X/refit_path")
nohup setsid bash "$N/refit_tail.sh" worker "$dir" "$head_path" >"$dir/console.log" 2>&1 </dev/null &
echo "$dir"
