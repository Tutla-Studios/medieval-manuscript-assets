#!/usr/bin/env bash
# Download in the background while processing what is already in raw/.
# 1) first batch from existing images  2) wait for downloads  3) run_full.sh for the rest.
# Logs: work/fetch.log, work/full_run.log. Run again to resume.
cd "$(dirname "$0")" || exit 1
PY=.venv/bin/python
mkdir -p work
(
  for attempt in 1 2 3 4 5 6; do
    $PY -u fetch.py --kinds objects,map,initials --per-root "${PER_ROOT:-120}" && break
    tail -n 3 work/fetch.log | grep -q "^STOPPED" && break
    sleep 300
  done
) >> work/fetch.log 2>&1 &
fetch=$!
{
  echo "=== $(date) FIRST BATCH extract"
  ok=0
  for attempt in 1 2 3 4 5 6; do
    $PY -u extract.py && { ok=1; break; }
    tail -n 3 work/full_run.log | grep -q "^STOPPED" && break
    sleep 20
  done
  $PY -u refine.py && $PY -u clean.py &&
  if [ $ok = 1 ]; then echo "=== $(date) FIRST BATCH READY"; else echo "=== $(date) FIRST BATCH INCOMPLETE"; fi
} >> work/full_run.log 2>&1
wait $fetch
exec bash ./run_full.sh
