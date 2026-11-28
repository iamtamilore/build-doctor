#!/usr/bin/env bash
set -u

PID_FILE="${BUILD_DOCTOR_DEMO_PID_FILE:-/tmp/build-doctor-agentware-demo.pid}"
STATUS_FILE="${BUILD_DOCTOR_DEMO_STATUS_FILE:-/tmp/build-doctor-agentware-live-status.json}"
last_stage=""

while true; do
  printf '\033[2J\033[H'
  now="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
  pid="waiting"
  if [[ -s "$PID_FILE" ]]; then
    pid="$(tr -d '[:space:]' < "$PID_FILE")"
    if ! kill -0 "$pid" 2>/dev/null; then
      pid="$pid (exited)"
    fi
  fi
  stage="waiting for trigger"
  if [[ -s "$STATUS_FILE" ]]; then
    stage="$(python3 - "$STATUS_FILE" <<'PY' 2>/dev/null || true
import json
import sys
from pathlib import Path
try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(f"{data.get('active_stage', 'unknown')} | safety={data.get('safety_state', 'unknown')}")
except Exception:
    print("unknown")
PY
)"
  fi
  printf '\033[1;36mLIVE CONTROL PANE\033[0m\n\n'
  printf '\033[1mUTC\033[0m\n%s\n\n' "$now"
  printf '\033[1mDEMO PID\033[0m\n%s\n\n' "$pid"
  printf '\033[1mCURRENT STAGE\033[0m\n%s\n\n' "$stage"
  printf '\033[2mNo keyboard interaction occurs during the run.\033[0m\n'
  sleep 0.25
done
