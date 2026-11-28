#!/usr/bin/env bash
# Runs method6_chain.sh steps one after another so the GPU is not left idle (2026-11-19).
#   METHOD6_PKG_SHA=... REQUIRE_PASS=<key or empty> STEPS="key:pilot:min_free_gb:keep_cache[:cache1,cache2] ..." bash method6_seq.sh
# - waits until no method6_chain.sh is running; the last chain must have ended with FINISHED (and, if REQUIRE_PASS is set, "<key> pilot solve: passed").
# - each step: optional model-cache deletion (only /workspace/mpr-*/.cache/huggingface/hub/models--* paths), then
#   KEYS=key PILOT=pilot MIN_FREE_GB=min_free_gb KEEP_MODEL_CACHE=keep_cache bash method6_chain.sh
# - a pilot step must report "<key> pilot solve: passed", otherwise the sequence stops. Any chain failure stops the sequence.
# - touch /workspace/METHOD6_SEQ_STOP to stop before the next step (the running step is not interrupted).
# r1 (2026-11-20): a full step also needs "<key> solve queue: ... FINISHED OK" (r0 accepted a failed solve queue and went on to delete caches);
#   waits for an r0 method6_seq.sh to exit and then removes its STOP file.
# Status: /workspace/QUEUE_METHOD6_SEQ_STATUS. The instance is NOT stopped.
set -uo pipefail
W=/workspace; ST=$W/QUEUE_METHOD6_SEQ_STATUS; CS=$W/QUEUE_METHOD6_CHAIN_STATUS
: "${METHOD6_PKG_SHA:?}" "${STEPS:?}"
say() { echo "$(date -u +%FT%TZ) method6-seq: $*" | tee -a "$ST"; }
running() { pgrep -f '^(/bin/)?(ba)?sh method6_chain\.sh' >/dev/null || pgrep -f 'bash method6_chain\.sh' >/dev/null; }
while pgrep -f 'method6_seq\.sh' >/dev/null; do sleep 30; done; rm -f "$W/METHOD6_SEQ_STOP"
say "r1 start; STEPS=[$STEPS] REQUIRE_PASS=${REQUIRE_PASS:-}"
while running; do sleep 60; done
last=$(tail -1 "$CS" 2>/dev/null || true)
echo "$last" | grep -q 'FINISHED' || { say "STOP: previous chain did not finish: $last"; exit 1; }
if [ -n "${REQUIRE_PASS:-}" ] && ! grep -q "${REQUIRE_PASS} pilot solve: passed" "$CS"; then say "STOP: no passed pilot for ${REQUIRE_PASS}"; exit 1; fi
for step in $STEPS; do
  [ -e "$W/METHOD6_SEQ_STOP" ] && { say "STOP file present; not starting $step"; exit 0; }
  IFS=: read -r KEY PILOT MINF KEEP DEL <<<"$step"
  for c in ${DEL//,/ }; do
    d=$W/${c%%/*}/.cache/huggingface/hub/${c#*/}
    case "$d" in $W/mpr-*/.cache/huggingface/hub/models--*) ;; *) say "STOP: refusing to delete $d"; exit 1 ;; esac
    [ -d "$d" ] && { rm -rf "$d"; say "deleted model cache $d"; }
  done
  say "step $KEY PILOT=$PILOT MIN_FREE_GB=$MINF KEEP_MODEL_CACHE=$KEEP started; free $(df -BG --output=avail $W | tail -1 | tr -dc 0-9) GB"
  n0=$(wc -l < "$CS" 2>/dev/null || echo 0)
  (cd $W && METHOD6_PKG_SHA="$METHOD6_PKG_SHA" KEYS="$KEY" PILOT="$PILOT" MIN_FREE_GB="$MINF" KEEP_MODEL_CACHE="$KEEP" \
     bash method6_chain.sh > "$W/method6_chain_${KEY}_p${PILOT}.log" 2>&1)
  rc=$?
  new=$(tail -n +"$((n0 + 1))" "$CS" 2>/dev/null)
  if [ $rc -ne 0 ] || ! echo "$new" | grep -q 'FINISHED'; then say "STOP: chain $KEY PILOT=$PILOT failed (rc $rc): $(echo "$new" | tail -1)"; exit 1; fi
  if [ "$PILOT" = 1 ] && ! echo "$new" | grep -q "$KEY pilot solve: passed"; then say "STOP: $KEY pilot did not pass: $(echo "$new" | grep 'pilot solve' | tail -1)"; exit 1; fi
  if [ "$PILOT" = 0 ] && ! echo "$new" | grep "$KEY solve queue:" | grep -q 'FINISHED OK'; then say "STOP: $KEY solve queue did not finish OK: $(echo "$new" | grep 'solve queue' | tail -1)"; exit 1; fi
  say "step $KEY PILOT=$PILOT done: $(echo "$new" | grep -E 'pilot solve|solve queue' | tail -1)"
done
say "ALL STEPS DONE"
