#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
export R_DATATABLE_NUM_THREADS=1 RCPP_PARALLEL_NUM_THREADS=1 READR_NUM_THREADS=1 MC_CORES=1
if [[ $1 == worker ]];then
  dir=$2
  echo "$$" > "$dir/pid"
  trap 'x=$?; echo "$x" > "$dir/exit_code"; echo "$(date -Iseconds) exit $x"' EXIT
  "$P" -u "$N/diagnosis_run.py" "$dir" "$3"
  exit
fi
case "$1" in core|base|all) ;; *) echo 'core, base or all';exit 2;;esac
r=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_refit_XXXX")
echo "$r"
nohup setsid bash "$N/diagnosis.sh" worker "$r" "$1" > "$r/console.log" 2>&1 </dev/null &
