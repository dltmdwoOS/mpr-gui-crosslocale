#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source name_audit_v2/env.sh
exec 8>"$X/archive_replay.lock"
flock -n 8
d=$(mktemp -d "$X/$(date +%Y%m%dT%H%M%S)_evidence_XXXX")
echo "$d"
echo $$ > "$d/worker.pid"
trap 'rc=$?; echo "$rc" > "$d/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
export MPR_ARCHIVE_REPLAY="$PWD/$d"
mkdir "$d/fresh"
for t in grids follow external screens controls orcf retrieval extra lineage provenance flow index; do
 echo "$(date -Iseconds) $t"
 "$P" -Bu "$N/check_archive.py" "$t" > "$d/$t.log" 2>&1 || {
   rc=$?
   tail -6 "$d/$t.log" >&2
   exit "$rc"
 }
done
"$P" -Bu "$N/check_archive.py"
