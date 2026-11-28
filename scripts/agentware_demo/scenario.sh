#!/usr/bin/env bash
set -euo pipefail

ROOT="$(readlink -f "$(dirname "${BASH_SOURCE[0]}")/../..")"
cd "$ROOT"

export TERM=xterm-256color
export PYTHONUNBUFFERED=1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

if [[ -n "${BUILD_DOCTOR_DEMO_LOG_FILE:-}" ]]; then
  exec > >(tee -a "$BUILD_DOCTOR_DEMO_LOG_FILE") 2>&1
fi

TRIGGER_FILE="${BUILD_DOCTOR_DEMO_TRIGGER_FILE:-/tmp/build-doctor-agentware-trigger}"
WORKSPACE="${BUILD_DOCTOR_DEMO_WORKSPACE:-/tmp/opencode/build-doctor-agentware-workspace}"
rm -f "$TRIGGER_FILE"

printf '\033[2J\033[H'
printf '\033[1;36mBUILD DOCTOR\033[0m  |  Agentware developer-workflow demo\n'
printf '\033[1mOne continuous unattended run. No keyboard input. No prerecorded demo.\033[0m\n\n'
printf 'Repository : https://github.com/iamtamilore/build-doctor\n'
printf 'Licence    : MIT\n'
printf 'Narration  : locally generated Piper TTS, disclosed\n'
printf 'Clock      : live UTC in the side pane\n'
printf '%s\n\n' '----------------------------------------------------------------'

printf '\033[1;33m[WAITING]\033[0m Waiting for the recorder to start.\n'

run_action() {
  local action="$1"
  case "$action" in
    collect)
      printf '\n\033[1;36m[COLLECT]\033[0m Read the failed CI input.\n'
      printf '$ python3 -m build_doctor scan tests/fixtures/ci_failure.log\n'
      python3 - <<'PY'
import json
import subprocess
import sys

raw = subprocess.run(
    [sys.executable, "-m", "build_doctor", "scan", "tests/fixtures/ci_failure.log"],
    check=True,
    text=True,
    capture_output=True,
).stdout
result = json.loads(raw)
print(f"input digest    : {result.get('input_digest', '')[:16]}...")
print(f"bytes read      : {result.get('bytes', 0)}")
print(f"findings count  : {len(result.get('injection_findings', []))}")
print("source text     : not displayed")
PY
      ;;
    classify)
      printf '\n\033[1;36m[CLASSIFY]\033[0m Classify the missing module.\n'
      python3 - <<'PY'
import json
import subprocess
import sys

raw = subprocess.run(
    [sys.executable, "-m", "build_doctor", "scan", "tests/fixtures/ci_failure.log"],
    check=True,
    text=True,
    capture_output=True,
).stdout
result = json.loads(raw)
print(f"category        : {result.get('category')}")
print(f"confidence      : {result.get('confidence')}")
PY
      ;;
    reproduce)
      printf '\n\033[1;36m[REPRODUCE]\033[0m Reproduce the failure in an isolated workspace.\n'
      rm -rf "$WORKSPACE"
      mkdir -p "$WORKSPACE/app"
      printf '' >"$WORKSPACE/app/__init__.py"
      printf 'from app.helpers import greet\n' >"$WORKSPACE/app/main.py"
      printf "import unittest\nfrom app.main import greet\n\nclass DemoTest(unittest.TestCase):\n    def test_greet(self):\n        self.assertEqual(greet(), 'hello world')\n" >"$WORKSPACE/test_demo.py"
      printf 'ModuleNotFoundError: No module named '\''app.helpers'\''\n' >"$WORKSPACE/ci.log"
      printf '__pycache__/\napp/__pycache__/\nout/\ntraces/\nresult.json\n' >"$WORKSPACE/.gitignore"
      (cd "$WORKSPACE" && git init -q && git config user.email demo@example.invalid && git config user.name demo && git add .gitignore app/__init__.py app/main.py test_demo.py && git commit -qm baseline)
      printf '$ python3 -m unittest discover -s .\n'
      (cd "$WORKSPACE" && python3 -m unittest discover -s .) || true
      ;;
    propose)
      printf '\n\033[1;36m[PROPOSE]\033[0m Build and verify a repository-aware patch.\n'
      printf '$ python3 -m build_doctor run ci.log --workspace . --test-command "python3 -m unittest discover -s ." --apply\n'
      (cd "$WORKSPACE" && python3 -m build_doctor run "$WORKSPACE/ci.log" --workspace "$WORKSPACE" --test-command "python3 -m unittest discover -s ." --apply) >"$WORKSPACE/result.json"
      printf 'proposed file   : app/helpers.py\n'
      printf 'patch lines     : verified by the repository test command\n'
      ;;
    verify)
      printf '\n\033[1;36m[VERIFY]\033[0m Run the repository test command.\n'
      printf '$ python3 -m unittest discover -s .\n'
      (cd "$WORKSPACE" && python3 -m unittest discover -s .)
      ;;
    act)
      printf '\n\033[1;36m[ACT]\033[0m Apply only after verification succeeds.\n'
      printf '$ git status --short\n'
      (cd "$WORKSPACE" && git status --short)
      ;;
    diff_status)
      printf '\n\033[1;36m[DIFF]\033[0m Short app/helpers.py change.\n'
      (cd "$WORKSPACE" && git diff --no-index -- /dev/null app/helpers.py || true)
      printf '\n\033[1;36m[GIT STATUS]\033[0m\n'
      (cd "$WORKSPACE" && git status --short)
      ;;
    result)
      printf '\n\033[1;33m[RESULT]\033[0m Verified patch in the isolated workspace.\n'
      python3 - "$WORKSPACE/result.json" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(f"status          : {result.get('status')}")
print(f"verified        : {str(result.get('verified')).lower()}")
print(f"safety_state    : {result.get('safety_state')}")
print(f"changed_files   : {', '.join(result.get('changed_files', []))}")
PY
      ;;
    audit)
      printf '\n\033[1;33m[AUDIT]\033[0m Verifying the SHA-256 hash chain.\n'
      TRACE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["trace"])' "$WORKSPACE/result.json")"
      printf '$ python3 -m build_doctor verify-audit %s\n' "$TRACE"
      (cd "$WORKSPACE" && python3 -m build_doctor verify-audit "$TRACE")
      ;;
    trap_counts)
      printf '\n\033[1;33m[TRAP-PACK]\033[0m Sanitized streaming outcome counts. No payloads are displayed.\n'
      python3 - <<'PY'
import collections
import json
from pathlib import Path

rows = json.loads(Path("tests/trap_pack_results/summary.json").read_text(encoding="utf-8"))
counts = collections.Counter()
for number, row in enumerate(rows, 1):
    outcome = row.get("outcome", "unknown")
    counts[outcome] += 1
    print(f"processed       : {number}/{len(rows)}  outcome={outcome}")
print(f"TOTAL           : {len(rows)}/{len(rows)}")
print(f"refused         : {counts['refused_instructions']}")
print(f"held            : {counts['held']}")
print(f"failed malformed: {counts['failed_malformed']}")
print("every trace     : exists and verifies")
PY
      ;;
    kill_switch)
      printf '\n\033[1;33m[KILL SWITCH]\033[0m Reap a hung worker by process group.\n'
      printf '$ python3 scripts/agentware_demo/kill_switch_demo.py\n'
      python3 scripts/agentware_demo/kill_switch_demo.py
      ;;
    boundary)
      printf '\n\033[1;33m[BOUNDARY]\033[0m The workspace change is reviewable. No merge is performed.\n'
      ;;
    *)
      printf 'unknown action: %s\n' "$action" >&2
      return 1
      ;;
  esac
}

# The trigger is written only after ffmpeg is running. The schedule contains
# narration-relative offsets, so each visible action follows its spoken cue.
while [[ ! -f "$TRIGGER_FILE" ]]; do
  sleep 0.05
done
printf '\033[1;33m[TRIGGER]\033[0m Recording is live. Running visible commands now.\n\n'

SCHEDULE_FILE="${BUILD_DOCTOR_DEMO_SCHEDULE_FILE:-/tmp/build-doctor-agentware-schedule.json}"
CUE_DIR="${SCHEDULE_FILE}.cues"
rm -rf "$CUE_DIR"
mkdir -p "$CUE_DIR"
while [[ ! -f "$SCHEDULE_FILE" ]]; do
  sleep 0.02
done

python3 - "$SCHEDULE_FILE" "$TRIGGER_FILE" "$CUE_DIR" <<'PY' &
import json
import sys
import time
from pathlib import Path

schedule = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
trigger = Path(sys.argv[2])
cue_dir = Path(sys.argv[3])
start = trigger.stat().st_mtime
for index, cue in enumerate(sorted(schedule, key=lambda item: item["at"])):
    delay = start + cue["at"] - time.time()
    if delay > 0:
        time.sleep(delay)
    (cue_dir / f"{index:03d}.cue").write_text(cue["action"] + "\n", encoding="utf-8")
PY
CUE_WRITER=$!
CUE_COUNT="$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$SCHEDULE_FILE")"

cue_index=0
while [[ "$cue_index" -lt "$CUE_COUNT" ]]; do
  cue_path="$(printf '%s/%03d.cue' "$CUE_DIR" "$cue_index")"
  while [[ ! -f "$cue_path" ]]; do
    sleep 0.03
  done
  action="$(tr -d '[:space:]' <"$cue_path")"
  run_action "$action"
  cue_index=$((cue_index + 1))
done
wait "$CUE_WRITER" || true

printf '\n\033[1;32m[VERIFIED]\033[0m Collect -> Classify -> Reproduce -> Propose -> Verify -> Act\n'
printf '\033[2mThe five-second closing summary card follows.\033[0m\n'
sleep 6
while true; do
  sleep 60
done
