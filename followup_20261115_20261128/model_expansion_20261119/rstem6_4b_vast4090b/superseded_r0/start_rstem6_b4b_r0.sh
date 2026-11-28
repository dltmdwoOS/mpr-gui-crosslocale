#!/usr/bin/env bash
# Waits until the running 6x6 queue (queue_b3_4b.sh / queue_6x6.sh) has ended, then starts queue_rstem6_b4b.sh (it refuses to start while another queue runs).
cd /workspace
echo "$(date -u +%FT%TZ) waiter: waiting for queue_b3_4b.sh / queue_6x6.sh to end" >> /workspace/QUEUE_RSTEM6B_STATUS
while pgrep -f 'queue_b3_4b\.sh|queue_6x6\.sh' >/dev/null 2>&1; do sleep 60; done
sleep 120
echo "$(date -u +%FT%TZ) waiter: 6x6 queue ended; starting queue_rstem6_b4b.sh" >> /workspace/QUEUE_RSTEM6B_STATUS
KEEP_MODEL_CACHE=1 bash queue_rstem6_b4b.sh
