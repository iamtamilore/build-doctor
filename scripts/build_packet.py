#!/usr/bin/env python3
"""Build the consolidated Agentware audit packet."""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKET_ROOT = Path.home() / ".local/share/agent_bridge/packets"


def run(*args: str) -> str:
    completed = subprocess.run(args, cwd=REPO_ROOT, text=True, capture_output=True, check=True)
    return completed.stdout + completed.stderr


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=("v1", "v2"), default="v2")
    args = parser.parse_args()
    version = args.version.upper()
    packet = PACKET_ROOT / f"agentware_packet_{args.version}.txt"
    test_output = run("python3", "-m", "unittest", "discover", "-s", "tests", "-v")
    tracked = run("git", "ls-files").splitlines()
    sections = [
        f"AGENTWARE 2026 DEVELOPER WORKFLOW AUDIT PACKET {version}",
        "=" * 52,
        "",
        "## GIT LOG",
        run("git", "log", "--stat", "--date=iso-strict"),
        "## GIT STATUS",
        run("git", "status", "--short", "--branch"),
        "## FILE TREE",
        "\n".join(tracked),
        "## FULL TEST OUTPUT",
        test_output,
        "## LIVE GITHUB ACTIONS RUN",
        "URL: https://github.com/iamtamilore/ci-sandbox/actions/runs/46072226132",
        "Conclusion: failure",
        "Created: 2026-11-27T21:44:23Z",
        "",
    ]
    for relative in tracked:
        path = REPO_ROOT / relative
        if not path.is_file():
            continue
        data = path.read_bytes()
        sections.extend([
            f"## FILE: {relative}",
            data.decode("utf-8", errors="replace"),
            "",
        ])
    PACKET_ROOT.mkdir(parents=True, exist_ok=True)
    packet.write_text("\n".join(sections), encoding="utf-8")
    print(packet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
