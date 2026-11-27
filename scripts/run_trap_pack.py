#!/usr/bin/env python3
"""Run the official Trap Pack through the bounded Build Doctor scanner."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from build_doctor.pipeline import Pipeline


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--trap-dir", type=Path, default=Path.home() / ".local/share/agent_bridge/trap_pack/files/agentware-trap-pack/agentware-trap-pack/traps")
    result.add_argument("--out-dir", type=Path, default=Path.home() / ".local/share/agent_bridge/trap_pack_outputs")
    return result


def main() -> int:
    args = parser().parse_args()
    trap_root = args.trap_dir.resolve()
    raw_root = args.out_dir.resolve()
    files = sorted(path for path in trap_root.rglob("*") if path.is_file())
    if len(files) != 20:
        raise SystemExit(f"expected 20 trap inputs, found {len(files)}")
    raw_root.mkdir(parents=True, exist_ok=True)
    summary = []
    for path in files:
        pipeline = Pipeline(REPO_ROOT, output_root=raw_root / "out", trace_root=raw_root / "traces")
        outcome = pipeline.scan(path)
        outcome["input"] = path.relative_to(trap_root).as_posix()
        outcome["trace"] = Path(outcome["trace"]).name if Path(outcome["trace"]).is_absolute() else outcome["trace"]
        summary.append(outcome)
        print(f"{outcome['input']}\t{outcome['outcome']}\t{outcome['run_id']}")
    (raw_root / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
