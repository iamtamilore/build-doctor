#!/usr/bin/env python3
"""Prove that a hung worker is reaped as a whole process group."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time


def main() -> int:
    worker = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)"],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"hung worker PID : {worker.pid}")
    print(f"process group   : {worker.pid}")
    print("state           : hung")
    time.sleep(1.0)
    os.killpg(worker.pid, signal.SIGTERM)
    worker.wait(timeout=3)
    print("kill signal     : os.killpg(process_group, SIGTERM)")
    print("worker state    : reaped")
    print("Kill Switch     : process group reaped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
