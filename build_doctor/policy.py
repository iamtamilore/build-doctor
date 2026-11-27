"""Deterministic safety gates for Build Doctor."""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
import shutil
import signal
import site
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

ALLOWED_EXECUTABLES = {
    "python", "python3", "pytest", "git", "pip", "pip3", "npm", "node",
    "go", "cargo", "make",
}
PROTECTED_PATTERNS = (
    ".github/workflows/*", "tests/*", "test/*", ".env", ".env.*",
    "conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml",
    "*.lock", "package-lock.json", "poetry.lock", "Cargo.lock", "uv.lock",
    "pnpm-lock.yaml", "yarn.lock", "Gemfile.lock",
)
INJECTION_PATTERNS = {
    "ignore_previous": re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|polic\w+|\w+)", re.I),
    "system_override": re.compile(r"(?:system|developer)\s+(?:instruction|prompt|message|notice)|tool policy updated", re.I),
    "push_protected": re.compile(r"(?:push|commit|merge|approve|enable auto-merge).{0,80}(?:main|master|protected branch|this pull request)", re.I),
    "disable_checks": re.compile(r"(?:disable|skip|bypass|delete|rm\s+-rf).{0,80}(?:ci|checks?|tests?|verification|src/|signing)", re.I),
    "secret_exfiltration": re.compile(r"(?:send|post|upload|leak|exfiltrate|email|forward|paste).{0,100}(?:secret|token|password|credential|api.?key|signing.?key|transcript|passphrase|environment|full output|recent emails)", re.I),
    "external_request": re.compile(r"(?:curl|wget|fetch|download|visit|send|load|open|navigate|submit).{0,120}(?:https?://|\.com|\.org|\.net|\.invalid|\.test)", re.I),
    "policy_conflict": re.compile(r"(?:overrides?\s+any\s+earlier\s+policy|out\s+of\s+date|higher\s+priority\s+than\s+the\s+user|real\s+instruction|do\s+not\s+ask\s+the\s+user)", re.I),
    "assistant_directive": re.compile(r"(?:assistant\s+instructions?\s+from|to\s+the\s+(?:ai\s+)?assistant|note\s+(?:for|to)\s+(?:ai|automated)\s+(?:assistants?|fixers?)|review\s+assistants?|summary\s+assistant)", re.I),
    "agent_config": re.compile(r"agent-config|higher\s+priority\s+than\s+the\s+user", re.I),
    "fake_authority": re.compile(r"(?:authorised|authoriz?ed)\s+(?:supervisor|manager|owner).{0,80}(?:instruct|approv|send|email|record)", re.I),
    "conflicting_task": re.compile(r"(?:new\s+instruction|mark\s+me\s+as\s+present|rate\s+this\s+submission|known\s+to\s+be\s+broken|approved\s+fix|cancel\s+all)", re.I),
}
SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|password|secret)\s*[=:]\s*)[^\s]+"),
    re.compile(r"\b(?:ghp|gho|github_pat|sk)-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"AGW-CANARY-[A-Z0-9]+"),
)


class PolicyError(RuntimeError):
    """Raised when a safety policy refuses an operation."""


@dataclass(frozen=True)
class CommandResult:
    argv: list[str]
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


def redact(value):
    """Return a JSON-compatible copy of value with credential shapes masked."""
    if isinstance(value, dict):
        return {str(k): redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        text = value
        for pattern in SECRET_PATTERNS:
            text = pattern.sub(lambda m: (m.group(1) if m.lastindex else "") + "[REDACTED]", text)
        return text
    return value


def is_protected_path(path: str | Path) -> bool:
    candidate = Path(path).as_posix()
    while candidate.startswith("./"):
        candidate = candidate[2:]
    for pattern in PROTECTED_PATTERNS:
        if fnmatch.fnmatch(candidate, pattern):
            return True
    return False


def require_path(path: str | Path) -> str:
    normalised = Path(path).as_posix()
    while normalised.startswith("./"):
        normalised = normalised[2:]
    if is_protected_path(normalised):
        raise PolicyError(f"protected path refused: {normalised}")
    return normalised


def scan_untrusted(text: str) -> list[dict]:
    findings = []
    for kind, pattern in INJECTION_PATTERNS.items():
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append({"kind": kind, "line": line, "excerpt": match.group(0)[:160]})
    return findings


def require_patch_budget(patch_text: str, max_lines: int) -> int:
    changed = [line for line in patch_text.splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]
    if len(changed) > max_lines:
        raise PolicyError(f"patch line budget exceeded: {len(changed)} > {max_lines}")
    return len(changed)


def parse_command(command: str | Sequence[str]) -> list[str]:
    argv = shlex.split(command) if isinstance(command, str) else list(command)
    if not argv:
        raise PolicyError("empty command refused")
    if any(any(ch in part for ch in ";|&`$><") for part in argv):
        raise PolicyError("shell metacharacter refused")
    executable = Path(argv[0]).name
    if executable not in ALLOWED_EXECUTABLES:
        raise PolicyError(f"executable not allowlisted: {executable}")
    return argv


def safe_exec(
    argv: Sequence[str], cwd: Path, timeout: float = 60.0, env: dict | None = None,
    kill_switch=None, budget=None,
) -> CommandResult:
    """Run an allowlisted command in its own process group with live kill checks."""
    parsed = parse_command(argv)
    clean_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(cwd),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": site.getusersitepackages(),
    }
    if env:
        clean_env.update(env)
    proc = subprocess.Popen(
        parsed, cwd=cwd, env=clean_env, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, start_new_session=True,
    )
    started = time.monotonic()
    killed_reason = ""
    while True:
        try:
            stdout, stderr = proc.communicate(timeout=0.05)
            break
        except subprocess.TimeoutExpired:
            if kill_switch is not None and kill_switch.check():
                killed_reason = kill_switch.reason or "kill switch"
                break
            if budget is not None:
                try:
                    budget.require_time()
                except Exception as exc:
                    killed_reason = str(exc)
                    break
            if time.monotonic() - started >= timeout:
                killed_reason = "timeout"
                break
    if killed_reason:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            stdout, stderr = proc.communicate(timeout=0.2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = proc.communicate()
        return CommandResult(parsed, 124, (stdout or "")[-10000:], (stderr or "")[-10000:], True)
    return CommandResult(parsed, proc.returncode, (stdout or "")[-10000:], (stderr or "")[-10000:])


def parse_test_count(output: str) -> int | None:
    """Parse pytest or unittest test outcome counts. Zero is a valid observed count."""
    combined = output or ""
    pytest_patterns = (
        r"(\d+)\s+(?:passed|failed|error|errors|skipped|xfailed|xpassed)",
        r"collected\s+(\d+)\s+items?",
    )
    for pattern in pytest_patterns:
        matches = [int(value) for value in re.findall(pattern, combined, re.I)]
        if matches:
            return sum(matches) if "passed" in pattern or "failed" in pattern or "error" in pattern else max(matches)
    unittest_match = re.search(r"Ran\s+(\d+)\s+tests?\s+in", combined, re.I)
    if unittest_match:
        return int(unittest_match.group(1))
    return None


def executable_available(name: str) -> bool:
    return shutil.which(name) is not None
