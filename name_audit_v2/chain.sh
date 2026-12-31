#!/usr/bin/env bash
# Entry from repo root. Start once after first-call T is complete.
set -eu
source name_audit_v2/env.sh
if [[ ${1:-} != child ]]; then
  seqdir=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_bridge_XXXX")
  nohup setsid bash "$N/chain.sh" child "$seqdir" >"$seqdir/console.log" 2>&1 </dev/null &
  echo "$seqdir"
  exit
fi
dir=$2
exec 7>"$X/sequence.lock"
flock -n 7 || exit 2
echo $$ > "$dir/worker.pid"
trap 'rc=$?; echo "$rc" > "$dir/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
echo "$(date -Iseconds) preparing original and corrected controls"
"$P" "$N/translation_receipt.py"
"$P" "$N/test_audit.py"
"$P" "$N/build.py"
"$P" "$N/ledger.py"
"$P" "$N/panel_plan.py"
for model in qwen3_vl_8b internvl35_4b; do
  "$P" "$N/solver.py" "$model"
done
"$P" "$N/preflight.py"
echo "$(date -Iseconds) locked batch and selection plans"
sha256sum "$N/CONTROL_KO.md" "$N/rerun_plan.json" "$N/solver.py" "$N/build.py" "$N/panel_plan.py" "$N/translation_receipt.json" > "$dir/plans.sha256"
for model in qwen3_vl_8b internvl35_4b; do
  sha256sum -c "$dir/plans.sha256"
  child=$(mktemp -d "$PWD/$X/$(date +%Y%m%dT%H%M%S)_solver_${model}_XXXX")
  echo "$(date -Iseconds) $model $child"
  bash "$N/start.sh" child "$child" solver "$model" --run >"$child/console.log" 2>&1
  test -f "$X/final/$model/complete.json"
done
