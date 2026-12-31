#!/usr/bin/env bash
set -eu
source name_audit_v2/env.sh
d=$(mktemp -d "$X/$(date +%Y%m%dT%H%M%S)_evidence_XXXX")
echo "$d"
for t in grids follow external screens controls orcf retrieval extra; do
 echo "$(date -Iseconds) $t"
 "$P" -Bu "$N/check_archive.py" "$t" > "$d/$t.log" 2>&1 || tail -6 "$d/$t.log"
done
"$P" -Bu "$N/check_archive.py"
