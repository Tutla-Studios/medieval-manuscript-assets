#!/usr/bin/env bash
# Full pipeline, meant to be left overnight. Every stage resumes: if it stops,
# run it again. Log: work/full_run.log
cd "$(dirname "$0")" || exit 1
PY=.venv/bin/python
mkdir -p work
{
  echo "=== $(date) fetch"
  $PY -u fetch.py --kinds objects,map,initials --per-root "${PER_ROOT:-120}" || exit 1
  echo "=== $(date) extract"
  ok=0
  for attempt in 1 2 3 4 5 6; do
    $PY -u extract.py && { ok=1; break; }
    echo "=== $(date) extract stopped (attempt $attempt)"
    tail -n 3 work/full_run.log | grep -q "^STOPPED" && break
    sleep 20
  done
  echo "=== $(date) refine" && $PY -u refine.py &&
  echo "=== $(date) clean" && $PY -u clean.py &&
  if [ $ok = 1 ]; then echo "=== $(date) FINISHED"; else echo "=== $(date) INCOMPLETE: run again to resume"; fi
} >> work/full_run.log 2>&1
