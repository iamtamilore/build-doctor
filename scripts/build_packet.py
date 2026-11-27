#!/usr/bin/env python3
"""Build the consolidated Agentware v1 audit packet."""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKET = Path.home() / ".local/share/agent_bridge/packets/agentware_packet_v1.txt"


def run(*args: str) -> str:
    completed = subprocess.run(args, cwd=REPO_ROOT, text=True, capture_output=True, check=True)
    return completed.stdout + completed.stderr


def main() -> int:
    test_output = run("python3", "-m", "unittest", "discover", "-s", "tests", "-v")
    tracked = run("git", "ls-files").splitlines()
    sections = [
        "AGENTWARE 2026 DEVELOPER WORKFLOW AUDIT PACKET V1",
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
        "URL: https://github.com/iamtamilore/ci-sandbox/actions/runs/46064034447",
        "Conclusion: failure",
        "Created: 2026-11-27T20:30:03Z",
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
    PACKET.parent.mkdir(parents=True, exist_ok=True)
    PACKET.write_text("\n".join(sections), encoding="utf-8")
    print(PACKET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
