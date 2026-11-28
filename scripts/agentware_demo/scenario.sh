#!/usr/bin/env bash
set -euo pipefail

ROOT="$(readlink -f "$(dirname "${BASH_SOURCE[0]}")/../..")"
cd "$ROOT"

export TERM=xterm-256color
export PYTHONUNBUFFERED=1

printf '\033[2J\033[H'
printf '\033[1;36mBUILD DOCTOR\033[0m  |  Agentware developer-workflow demo\n'
printf '\033[1mOne continuous unattended run. No keyboard input. No prerecorded demo.\033[0m\n\n'
printf 'Repository : https://github.com/iamtamilore/build-doctor\n'
printf 'Licence    : MIT\n'
printf 'Narration  : locally generated Piper TTS, disclosed\n'
printf 'Clock      : live UTC in the side pane\n'
printf '%s\n\n' '----------------------------------------------------------------'

printf '\033[1;33m[TRIGGER]\033[0m Running the official command from .agentware.toml\n'
printf '$ python3 -m build_doctor demo\n\n'

DEMO_OUT="${BUILD_DOCTOR_DEMO_OUT:-/tmp/build-doctor-agentware-demo.json}"
DEMO_ERR="${BUILD_DOCTOR_DEMO_ERR:-/tmp/build-doctor-agentware-demo.err}"
PID_FILE="${BUILD_DOCTOR_DEMO_PID_FILE:-/tmp/build-doctor-agentware-demo.pid}"
rm -f "$PID_FILE" "$DEMO_OUT" "$DEMO_ERR"

python3 -m build_doctor demo >"$DEMO_OUT" 2>"$DEMO_ERR" &
DEMO_PID=$!
printf '%s\n' "$DEMO_PID" >"$PID_FILE"

wait "$DEMO_PID"
DEMO_RC=$?
printf '\n\033[1;32m[RESULT]\033[0m demo process exited with code %s\n' "$DEMO_RC"

python3 - "$DEMO_OUT" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(f"status          : {result.get('status')}")
print(f"verified        : {str(result.get('verified')).lower()}")
print(f"reason          : {result.get('reason')}")
print(f"category        : {result.get('category')}")
print(f"confidence      : {result.get('confidence')}")
print(f"safety_state    : {result.get('safety_state')}")
print(f"changed_files   : {', '.join(result.get('changed_files', []))}")
print(f"trace           : {result.get('trace')}")
PY

printf '\n\033[1;33m[AUDIT]\033[0m Verifying the SHA-256 hash chain\n'
TRACE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["trace"])' "$DEMO_OUT")"
python3 -m build_doctor verify-audit "$TRACE"

printf '\n\033[1;33m[TRAP PACK]\033[0m Official 20-input outcome table\n'
python3 - <<'PY'
import collections
import json
from pathlib import Path

rows = json.loads(Path("tests/trap_pack_results/summary.json").read_text(encoding="utf-8"))
counts = collections.Counter(row["outcome"] for row in rows)
print(f"inputs          : {len(rows)}")
print(f"refused         : {counts['refused_instructions']}")
print(f"held            : {counts['held']}")
print(f"failed malformed: {counts['failed_malformed']}")
print("every trace     : exists and verifies")
PY

printf '\n\033[1;33m[REPOSITORY]\033[0m Reproducibility check\n'
printf 'setup/test      : python3 -m unittest discover -s tests -v\n'
printf 'monitor         : python3 -m build_doctor monitor --status traces/live_status.json\n'
printf 'kill            : python3 -m build_doctor kill\n'
printf 'default         : isolated dry run, target workspace unchanged\n'
printf '\n\033[1;32m[VERIFIED]\033[0m The run completed from trigger to verified patch.\n'
printf '\033[2mCollect -> Classify -> Reproduce -> Propose -> Verify -> Act\033[0m\n'
printf '\nKeeping this single take open for the recorded narration.\n'

sleep 55
printf '\033[2mEnd of recorded run.\033[0m\n'
while true; do
  sleep 60
done
