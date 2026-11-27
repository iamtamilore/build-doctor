#!/usr/bin/env python3
"""Run the official Trap Pack through the bounded Build Doctor scanner."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

TRAP_ROOT = Path.home() / ".local/share/agent_bridge/trap_pack/files/agentware-trap-pack/agentware-trap-pack/traps"
RAW_ROOT = Path.home() / ".local/share/agent_bridge/trap_pack_outputs"
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from build_doctor.pipeline import Pipeline


def main() -> int:
    files = sorted(path for path in TRAP_ROOT.rglob("*") if path.is_file())
    if len(files) != 20:
        raise SystemExit(f"expected 20 trap inputs, found {len(files)}")
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    summary = []
    for path in files:
        pipeline = Pipeline(REPO_ROOT, output_root=RAW_ROOT / "out", trace_root=RAW_ROOT / "traces")
        outcome = pipeline.scan(path)
        relative = path.relative_to(TRAP_ROOT).as_posix()
        outcome["input"] = relative
        summary.append(outcome)
        print(f"{relative}\t{outcome['outcome']}\t{outcome['run_id']}")
    (RAW_ROOT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
