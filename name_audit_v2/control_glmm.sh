#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
if [[ $1 == worker ]];then
  export RUN=$2 R_DATATABLE_NUM_THREADS=1 RCPP_PARALLEL_NUM_THREADS=1 READR_NUM_THREADS=1 MC_CORES=1
  shift 2
  echo $$ > "$RUN/pid"
  trap 'rc=$?; echo "$rc" > "$RUN/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
  "$P" -Bu "$N/control_glmm.py" "$@"
else
  run=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_controls_XXXX")
  nohup setsid bash "$N/control_glmm.sh" worker "$run" "$@" > "$run/console.log" 2>&1 </dev/null &
  echo "$run" | tee "$X/control_path"
fi
