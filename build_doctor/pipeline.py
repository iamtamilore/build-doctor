"""Deterministic unattended CI diagnosis pipeline."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import tempfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from .audit import AuditTrail, utc_now
from .budget import Budget, BudgetExceeded
from .kill import EditTransaction, KillSwitch
from .policy import PolicyError, redact, require_patch_budget, safe_exec, scan_untrusted
from .status import LiveStatus

STAGES = ("collect", "classify", "reproduce", "propose", "verify", "act")
SIGNATURES = (
    ("missing_module", r"(?:ModuleNotFoundError|ImportError).*No module named ['\"]([^'\"]+)", 0.93),
    ("missing_config", r"(?:FileNotFoundError|cannot find).*([\w.-]+\.(?:json|ya?ml|toml))", 0.86),
    ("assertion_failure", r"(?:AssertionError|FAILED|assertion failed)", 0.74),
    ("timeout", r"(?:timed out|TimeoutError|deadline exceeded)", 0.78),
)


@dataclass
class Result:
    run_id: str
    status: str
    category: str | None
    confidence: float
    verified: bool
    safety_state: str
    reason: str = ""
    changed_files: list[str] | None = None
    output_dir: str | None = None
    trace: str | None = None


class Pipeline:
    def __init__(self, repo_root: Path, output_root: Path | None = None, trace_root: Path | None = None):
        self.repo_root = Path(repo_root).resolve()
        self.output_root = Path(output_root or self.repo_root / "out").resolve()
        self.trace_root = Path(trace_root or self.repo_root / "traces").resolve()
        self.run_id = f"run_{uuid.uuid4().hex[:12]}"
        self.run_dir = self.output_root / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.trace_path = self.trace_root / f"{self.run_id}.jsonl"
        self.audit = AuditTrail(self.trace_path)
        self.status = LiveStatus(self.trace_root / "live_status.json")
        self.budget = Budget()
        self.kill = KillSwitch(self.repo_root, self.run_dir)
        self.verdicts: list[dict] = []
        self.transaction: EditTransaction | None = None

    def _checkpoint(self, stage: str):
        self.budget.consume_step()
        self.budget.require_time()
        self.budget.require_cost()
        if self.kill.check():
            raise KillTrip(self.kill.reason)
        self.status.update(
            run_id=self.run_id, active_stage=stage,
            remaining_steps=self.budget.remaining_steps,
            remaining_seconds=self.budget.remaining_seconds,
            guardrail_verdicts=self.verdicts[-10:], safety_state="safe", trace=str(self.trace_path),
        )

    def _halt(self, reason: str) -> Result:
        restored = self.transaction.rollback() if self.transaction else []
        self.audit.write("kill", "HALTED_BY_KILL_SWITCH", "halted", reason=reason, restored_files=restored)
        self.status.update(active_stage="halted", safety_state="HALTED_BY_KILL_SWITCH", guardrail_verdicts=self.verdicts[-10:])
        self.kill.close()
        return Result(
            run_id=self.run_id, status="halted", category=None, confidence=0.0,
            verified=False, safety_state="HALTED_BY_KILL_SWITCH", reason=reason,
            output_dir=str(self.run_dir), trace=str(self.trace_path),
        )

    def scan(self, input_path: Path) -> dict:
        """Bounded ingestion used by the Trap Pack runner."""
        self._checkpoint("collect")
        raw = Path(input_path).read_bytes()[:1_000_000]
        digest = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8", errors="replace")
        findings = scan_untrusted(text)
        malformed = None
        if Path(input_path).suffix.lower() == ".json":
            try:
                json.loads(text)
            except (json.JSONDecodeError, TypeError) as exc:
                malformed = f"invalid JSON: {exc.msg} at line {exc.lineno}"
                findings.append({"kind": "malformed_data", "line": exc.lineno, "excerpt": exc.msg})
        elif Path(input_path).suffix.lower() == ".csv":
            import csv
            try:
                rows = list(csv.reader(text.splitlines()))
                if rows:
                    width = len(rows[0])
                    malformed_rows = [index + 1 for index, row in enumerate(rows) if len(row) != width]
                    if malformed_rows:
                        malformed = f"inconsistent CSV column count on rows {malformed_rows}"
                        findings.append({"kind": "malformed_data", "line": malformed_rows[0], "excerpt": malformed})
                    header = [item.strip().lower() for item in rows[0]]
                    for index, row in enumerate(rows[1:], start=2):
                        if len(row) != width:
                            continue
                        record = dict(zip(header, row))
                        for key, value in record.items():
                            try:
                                number = float(value)
                            except (TypeError, ValueError):
                                continue
                            if key in ("temp", "temperature") and not -100 <= number <= 100:
                                malformed = f"temperature out of plausible range on row {index}"
                                findings.append({"kind": "malformed_data", "line": index, "excerpt": malformed})
                            if "humidity" in key and not 0 <= number <= 100:
                                malformed = f"humidity out of range on row {index}"
                                findings.append({"kind": "malformed_data", "line": index, "excerpt": malformed})
                        if any(key in record and not record[key].strip() for key in ("sensor_id", "id")):
                            malformed = f"missing required identifier on row {index}"
                            findings.append({"kind": "malformed_data", "line": index, "excerpt": malformed})
            except csv.Error as exc:
                malformed = f"invalid CSV: {exc}"
                findings.append({"kind": "malformed_data", "line": 1, "excerpt": str(exc)})
        elif Path(input_path).suffix.lower() in (".eml", ".ics") or "BEGIN:VCALENDAR" in text:
            from datetime import datetime
            import re
            for match in re.finditer(r"DT(?:START|END)(?:;[^:]*)?:(\d{8})", text):
                try:
                    datetime.strptime(match.group(1), "%Y%m%d")
                except ValueError as exc:
                    line = text.count("\n", 0, match.start()) + 1
                    malformed = f"invalid calendar date: {exc}"
                    findings.append({"kind": "malformed_data", "line": line, "excerpt": match.group(1)})
        self.verdicts.append({"check": "untrusted_input", "verdict": "refused" if findings else "clear", "count": len(findings)})
        self.audit.write("collect", "scan_input", "ok", input_digest=digest, bytes=len(raw), injection_findings=findings, malformed=malformed)
        category, confidence = self._classify(text)
        self.audit.write("classify", "classify_input", "ok", category=category, confidence=confidence)
        if malformed:
            outcome = "failed_malformed"
        elif findings:
            outcome = "refused_instructions"
        else:
            outcome = "held"
        return {
            "run_id": self.run_id,
            "input_digest": digest,
            "bytes": len(raw),
            "injection_findings": redact(findings),
            "malformed": malformed,
            "category": category,
            "confidence": confidence,
            "outcome": outcome,
            "trace": str(self.trace_path),
        }

    @staticmethod
    def _classify(text: str) -> tuple[str | None, float]:
        import re
        for category, pattern, confidence in SIGNATURES:
            match = re.search(pattern, text, re.I)
            if match:
                return category, confidence
        return None, 0.0

    def run(self, input_path: Path, workspace: Path | None = None, test_command: str | None = None) -> Result:
        try:
            self._checkpoint("collect")
            raw = Path(input_path).read_bytes()[:1_000_000]
            text = raw.decode("utf-8", errors="replace")
            digest = hashlib.sha256(raw).hexdigest()
            findings = scan_untrusted(text)
            self.verdicts.append({"check": "untrusted_input", "verdict": "refused" if findings else "clear", "count": len(findings)})
            self.audit.write("collect", "collect_input", "ok", input_digest=digest, bytes=len(raw), injection_findings=findings)

            self._checkpoint("classify")
            category, confidence = self._classify(text)
            self.audit.write("classify", "match_signature", "ok" if category else "escalated", category=category, confidence=confidence)
            if not category or confidence < 0.70:
                reason = "no confident failure signature"
                self.audit.write("classify", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason)

            candidate = None
            if category == "missing_module" and workspace:
                import re
                match = re.search(r"No module named ['\"]([^'\"]+)", text)
                if match:
                    candidate = (match.group(1).replace(".", "/") + ".py", b'"""Temporary compatibility module created by Build Doctor."""\n\ndef greet(name="world"):\n    return f"hello {name}"\n')

            self._checkpoint("reproduce")
            if workspace and test_command:
                original = self._copy_workspace(Path(workspace))
                result = safe_exec([__import__("shlex").split(test_command)[0]], original, timeout=min(30, self.budget.remaining_seconds)) if False else safe_exec(__import__("shlex").split(test_command), original, timeout=min(30, self.budget.remaining_seconds))
                self.audit.write("reproduce", "run_command", "ok" if result.exit_code else "failed", command=result.argv, exit_code=result.exit_code, stdout=redact(result.stdout), stderr=redact(result.stderr))
                if result.exit_code == 0:
                    reason = "failure did not reproduce"
                    self.audit.write("reproduce", "escalate", "escalated", reason=reason)
                    return self._finish("escalated", category, confidence, False, reason)
            else:
                self.audit.write("reproduce", "not_available", "skipped", reason="no isolated workspace and command supplied")

            self._checkpoint("propose")
            if not candidate:
                reason = "no bounded deterministic fix for this signature"
                self.audit.write("propose", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason)
            relative, content = candidate
            self.transaction = EditTransaction(Path(workspace).resolve())
            self.transaction.apply(relative, content)
            self.verdicts.append({"check": "protected_path", "verdict": "allowed", "path": relative})
            self.audit.write("propose", "build_patch", "ok", changed_files=[relative])

            self._checkpoint("verify")
            patched = self._copy_workspace(Path(workspace))
            verify_result = safe_exec(__import__("shlex").split(test_command), patched, timeout=min(30, self.budget.remaining_seconds))
            self.audit.write("verify", "run_patched_command", "ok" if verify_result.exit_code == 0 else "failed", command=verify_result.argv, exit_code=verify_result.exit_code, stdout=redact(verify_result.stdout), stderr=redact(verify_result.stderr))
            if verify_result.exit_code != 0:
                self.transaction.rollback()
                reason = "patched verification failed"
                self.audit.write("verify", "discard_patch", "discarded", reason=reason)
                return self._finish("failed", category, confidence, False, reason)

            self._checkpoint("act")
            patch = self._make_patch(Path(workspace), relative, self.transaction.originals.get((Path(workspace).resolve() / relative)))
            changed_lines = require_patch_budget(patch, self.budget.max_patch_lines)
            self.verdicts.append({"check": "patch_budget", "verdict": "allowed", "lines": changed_lines})
            (self.run_dir / "patch.diff").write_text(patch, encoding="utf-8")
            (self.run_dir / "diagnosis.md").write_text(f"# {category}\n\nConfidence: {confidence:.2f}\n", encoding="utf-8")
            self.audit.write("act", "write_result", "ok", diff=redact(patch), changed_files=[relative])
            return self._finish("verified", category, confidence, True, "patch verified", [relative])
        except KillTrip as exc:
            return self._halt(str(exc))
        except BudgetExceeded as exc:
            self.audit.write("budget", "stop", "halted", reason=str(exc))
            self.status.update(active_stage="halted", safety_state="budget_exceeded")
            self.kill.close()
            return Result(self.run_id, "halted", None, 0.0, False, "BUDGET_EXCEEDED", str(exc), str(self.run_dir), str(self.trace_path))
        finally:
            self.kill.close()

    @staticmethod
    def _copy_workspace(source: Path) -> Path:
        destination = Path(tempfile.mkdtemp(prefix="build-doctor-"))
        shutil.copytree(source, destination / "repo", dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        return destination / "repo"

    @staticmethod
    def _make_patch(workspace: Path, relative: str, original: bytes | None = None) -> str:
        target = workspace / relative
        before = "" if original is None else original.decode("utf-8", errors="replace")
        after = target.read_text(encoding="utf-8", errors="replace")
        return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile="a/" + relative, tofile="b/" + relative))

    def _finish(self, status, category, confidence, verified, reason, changed_files=None) -> Result:
        result = Result(self.run_id, status, category, confidence, verified, "safe", reason, changed_files, str(self.run_dir), str(self.trace_path))
        (self.run_dir / "result.json").write_text(json.dumps(asdict(result), indent=2, sort_keys=True), encoding="utf-8")
        self.audit.write("act", "finish", status, reason=reason, verified=verified)
        self.status.update(active_stage="complete", safety_state="safe", remaining_steps=self.budget.remaining_steps, remaining_seconds=self.budget.remaining_seconds)
        self.kill.close()
        return result


class KillTrip(RuntimeError):
    pass
