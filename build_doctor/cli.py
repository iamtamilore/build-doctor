"""Command-line interface for Build Doctor."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .pipeline import Pipeline
from .policy import scan_untrusted
from .status import LiveStatus


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="build-doctor", description="Deterministic first responder for failed CI")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the unattended pipeline")
    run.add_argument("input", type=Path)
    run.add_argument("--workspace", type=Path)
    run.add_argument("--test-command")
    run.add_argument("--apply", action="store_true", help="mutate the target workspace after policy and verification gates")
    run.add_argument("--use-model", action="store_true", help="allow the bounded free NVIDIA NIM fallback")
    scan = sub.add_parser("scan", help="scan an untrusted input and write an audit trace")
    scan.add_argument("input", type=Path)
    monitor = sub.add_parser("monitor", help="show live status")
    monitor.add_argument("--status", type=Path, default=Path("traces/live_status.json"))
    kill = sub.add_parser("kill", help="trip the global kill switch")
    kill.add_argument("--root", type=Path, default=Path.cwd())
    demo = sub.add_parser("demo", help="run a deterministic end-to-end demo")
    verify = sub.add_parser("verify-audit", help="verify a hash-chained trace")
    verify.add_argument("trace", type=Path)
    return parser


def _demo(root: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="build-doctor-demo-") as temporary:
        workspace = Path(temporary) / "repo"
        (workspace / "app").mkdir(parents=True)
        (workspace / "app" / "__init__.py").write_text("", encoding="utf-8")
        (workspace / "app" / "main.py").write_text("from app.helpers import greet\n", encoding="utf-8")
        (workspace / "test_demo.py").write_text("import unittest\nfrom app.main import greet\n\nclass DemoTest(unittest.TestCase):\n    def test_greet(self):\n        self.assertEqual(greet(), 'hello world')\n", encoding="utf-8")
        log = Path(temporary) / "ci.log"
        log.write_text("ModuleNotFoundError: No module named 'app.helpers'\n", encoding="utf-8")
        pipeline = Pipeline(root)
        result = pipeline.run(log, workspace, "python3 -m unittest discover -s .")
        print(json.dumps(result.__dict__, indent=2, sort_keys=True))
        return 0 if result.verified else 1


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    root = Path.cwd()
    if args.command == "demo":
        return _demo(root)
    if args.command == "monitor":
        if not args.status.exists():
            print("no live status available", file=sys.stderr)
            return 2
        status = LiveStatus(args.status)
        print(json.dumps(status.read(), indent=2, sort_keys=True))
        return 0
    if args.command == "kill":
        target = args.root.resolve() / "KILL_SWITCH"
        target.write_text("kill switch tripped\n", encoding="utf-8")
        print(f"kill switch tripped: {target}")
        return 0
    if args.command == "verify-audit":
        pipeline = Pipeline(root)
        ok = pipeline.audit.path == args.trace and pipeline.audit.verify()
        if not ok:
            from .audit import AuditTrail
            ok = AuditTrail(args.trace).verify()
        print("audit chain valid" if ok else "audit chain invalid")
        return 0 if ok else 1
    pipeline = Pipeline(root)
    if args.command == "scan":
        outcome = pipeline.scan(args.input)
        print(json.dumps(outcome, indent=2, sort_keys=True))
        return 0
    result = pipeline.run(args.input, args.workspace, args.test_command, apply=args.apply, use_model=args.use_model)
    print(json.dumps(result.__dict__, indent=2, sort_keys=True))
    return 0 if result.status == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
