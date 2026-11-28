#!/usr/bin/env python3
"""Prove that a hung worker process group is reaped live."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    with tempfile.NamedTemporaryFile(prefix="build-doctor-kill-", suffix=".pid", delete=False) as handle:
        child_pid_file = Path(handle.name)
    child_pid_file.unlink(missing_ok=True)
    worker_code = (
        "import pathlib,subprocess,sys,time; "
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(300)']); "
        "pathlib.Path(sys.argv[1]).write_text(str(child.pid)); "
        "time.sleep(300)"
    )
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(child_pid_file)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not child_pid_file.exists():
        time.sleep(0.05)
    if not child_pid_file.exists():
        os.killpg(worker.pid, signal.SIGTERM)
        raise SystemExit("child pid was not published")
    child_pid = int(child_pid_file.read_text(encoding="utf-8"))
    child_pid_file.unlink(missing_ok=True)
    print(f"hung worker PID : {worker.pid}")
    print(f"child PID       : {child_pid}")
    print(f"process group   : {worker.pid}")
    print("state           : hung")
    time.sleep(1.0)
    os.killpg(worker.pid, signal.SIGTERM)
    worker.wait(timeout=3)
    try:
        os.waitpid(child_pid, 0)
    except ChildProcessError:
        pass
    time.sleep(0.1)
    try:
        os.kill(child_pid, 0)
    except ProcessLookupError:
        pass
    else:
        raise SystemExit("child survived the process-group kill")
    assert worker.poll() is not None
    print("kill signal     : os.killpg(process_group, SIGTERM)")
    print("worker state    : reaped")
    print("child state     : reaped")
    print("Kill Switch     : process group reaped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
