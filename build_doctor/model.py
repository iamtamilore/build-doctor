"""Optional bounded free-NIM repair fallback through the local ask.py gateway."""
from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path

MODEL = "nvidia/minimaxai/minimax-m3.1-flash"
MAX_TOKENS = 1200


def request_model_repair(workspace: Path, failure_text: str) -> dict[str, bytes]:
    """Ask only for a bounded JSON edit set. The caller applies all safety gates."""
    listing = []
    for path in sorted(workspace.rglob("*.py")):
        if "tests" in path.parts or ".git" in path.parts:
            continue
        listing.append(path.relative_to(workspace).as_posix())
    prompt = (
        "Return only JSON with an edits array. Each edit has path and content. "
        "Make the smallest deterministic repair for the CI failure. Do not edit tests, workflows, environment files, lockfiles, or secrets. "
        f"Application files: {listing[:40]}\nFailure:\n{failure_text[:6000]}"
    )
    command = [
        "python3", str(Path.home() / ".llm/ask.py"), "call", "build-doctor-repair", prompt,
        "--model", MODEL, "--max-tokens", str(MAX_TOKENS), "--effort", "off",
        "--purpose", "bounded optional Build Doctor repair fallback",
    ]
    completed = subprocess.run(command, text=True, capture_output=True, timeout=60, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"free NIM fallback failed: {completed.stderr[-500:]}")
    text = completed.stdout.strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise RuntimeError("free NIM fallback did not return JSON")
    payload = json.loads(text[start:end + 1])
    edits = {}
    for edit in payload.get("edits", []):
        path = str(edit.get("path", ""))
        content = str(edit.get("content", ""))
        if not path or not content:
            continue
        if path.endswith(".py"):
            ast.parse(content)
        edits[path] = content.encode("utf-8")
    return edits
