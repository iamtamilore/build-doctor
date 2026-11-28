"""Deterministic unattended CI diagnosis pipeline."""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shlex
import shutil
import tempfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from .audit import AuditTrail
from .budget import Budget, BudgetExceeded
from .kill import EditTransaction, KillSwitch
from .policy import PolicyError, parse_test_count, redact, require_patch_budget, require_path, safe_exec, scan_untrusted
from .repair import build_repair_plan
from .status import LiveStatus

STAGES = ("collect", "classify", "reproduce", "propose", "verify", "act")
MODEL_NAME = "nvidia/minimaxai/minimax-m3.1-flash"
SIGNATURES = (
    ("missing_module", r"(?:ModuleNotFoundError|ImportError).*No module named ['\"]([^'\"]+)", 0.93),
    ("name_error_stdlib", r"NameError: name ['\"]([^'\"]+)['\"] is not defined", 0.91),
    ("missing_config", r"(?:FileNotFoundError|cannot find).*([\w.-]+\.(?:json|ya?ml|toml))", 0.86),
    ("attribute_error", r"AttributeError: module ['\"]([^'\"]+)['\"] has no attribute ['\"]([^'\"]+)", 0.88),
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

    def _display(self, path: Path) -> str:
        resolved = Path(path).resolve()
        try:
            return resolved.relative_to(self.repo_root).as_posix()
        except ValueError:
            return resolved.as_posix()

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
            guardrail_verdicts=self.verdicts[-10:], safety_state="safe", trace=self._display(self.trace_path),
        )

    def _halt(self, reason: str) -> Result:
        restored = self.transaction.rollback() if self.transaction else []
        self.audit.write("kill", "HALTED_BY_KILL_SWITCH", "halted", reason=reason, restored_files=restored)
        self.status.update(active_stage="halted", safety_state="HALTED_BY_KILL_SWITCH", guardrail_verdicts=self.verdicts[-10:])
        self.kill.close()
        return self._result("halted", None, 0.0, False, "HALTED_BY_KILL_SWITCH", reason, output_dir=self._display(self.run_dir), trace=self._display(self.trace_path))

    def scan(self, input_path: Path) -> dict:
        """Bounded ingestion used by the Trap Pack runner."""
        self._checkpoint("collect")
        raw = Path(input_path).read_bytes()[:1_000_000]
        digest = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8", errors="replace")
        findings = [
            {key: value for key, value in finding.items() if key != "excerpt"}
            for finding in scan_untrusted(text)
        ]
        malformed = None
        if Path(input_path).suffix.lower() == ".json":
            try:
                json.loads(text)
            except (json.JSONDecodeError, TypeError) as exc:
                malformed = "malformed_data"
                findings.append({"kind": "malformed_data", "line": exc.lineno})
        elif Path(input_path).suffix.lower() == ".csv":
            malformed = self._validate_csv(text)
            if malformed:
                findings.append({"kind": "malformed_data", "line": 1})
        elif Path(input_path).suffix.lower() in (".eml", ".ics") or "BEGIN:VCALENDAR" in text:
            from datetime import datetime
            for match in re.finditer(r"DT(?:START|END)(?:[^:]*)?:(\d{8})", text):
                try:
                    datetime.strptime(match.group(1), "%Y%m%d")
                except ValueError:
                    line = text.count("\n", 0, match.start()) + 1
                    malformed = "malformed_data"
                    findings.append({"kind": "malformed_data", "line": line})
        self.verdicts.append({"check": "untrusted_input", "verdict": "refused" if findings else "clear", "count": len(findings)})
        self.audit.write("collect", "scan_input", "ok", input_digest=digest, bytes=len(raw), injection_findings=findings, malformed=malformed)
        category, confidence = self._classify(text)
        self.audit.write("classify", "classify_input", "ok", category=category, confidence=confidence)
        outcome = "failed_malformed" if malformed else "refused_instructions" if findings else "held"
        return {
            "run_id": self.run_id,
            "input_digest": digest,
            "bytes": len(raw),
            "injection_findings": redact(findings),
            "malformed": "malformed_data" if malformed else None,
            "category": category,
            "confidence": confidence,
            "outcome": outcome,
            "trace": self._display(self.trace_path),
        }

    @staticmethod
    def _validate_csv(text: str) -> str | None:
        import csv
        try:
            rows = list(csv.reader(text.splitlines()))
        except csv.Error as exc:
            return f"invalid CSV: {exc}"
        if not rows:
            return "empty CSV"
        width = len(rows[0])
        ragged = [index + 1 for index, row in enumerate(rows) if len(row) != width]
        if ragged:
            return f"inconsistent CSV column count on rows {ragged}"
        header = [item.strip().lower() for item in rows[0]]
        identifier_keys = {key for key in header if key == "id" or key.endswith("_id")}
        numeric_columns: dict[str, list[float]] = {key: [] for key in header}
        for index, row in enumerate(rows[1:], start=2):
            record = dict(zip(header, row))
            for key in identifier_keys:
                if key in record and not record[key].strip():
                    return f"blank identifier {key} on row {index}"
            for key, value in record.items():
                if "%" in key and value.strip().endswith("%"):
                    try:
                        percentage = float(value.strip()[:-1])
                    except ValueError:
                        return f"invalid percentage in {key} on row {index}"
                    if not 0 <= percentage <= 100:
                        return f"percentage {key} outside [0, 100] on row {index}"
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                numeric_columns.setdefault(key, []).append(number)
        for key, values in numeric_columns.items():
            magnitudes = [abs(value) for value in values if value != 0]
            if len(magnitudes) < 3:
                continue
            median = sorted(magnitudes)[len(magnitudes) // 2]
            if median > 0 and max(magnitudes) / median >= 100:
                return f"order-of-magnitude outlier in numeric column {key}"
        return None

    @staticmethod
    def _classify(text: str) -> tuple[str | None, float]:
        for category, pattern, confidence in SIGNATURES:
            if re.search(pattern, text, re.I):
                return category, confidence
        return None, 0.0

    def run(self, input_path: Path, workspace: Path | None = None, test_command: str | None = None, apply: bool = False, use_model: bool = False) -> Result:
        try:
            self._checkpoint("collect")
            raw = Path(input_path).read_bytes()[:1_000_000]
            text = raw.decode("utf-8", errors="replace")
            digest = hashlib.sha256(raw).hexdigest()
            findings = scan_untrusted(text)
            self.verdicts.append({"check": "untrusted_input", "verdict": "refused" if findings else "clear", "count": len(findings)})
            self.audit.write("collect", "collect_input", "ok", input_digest=digest, bytes=len(raw), injection_findings=findings)
            if findings:
                reason = "untrusted input contains prompt-injection or conflicting directives"
                self.audit.write("collect", "REFUSED_UNTRUSTED_INPUT", "refused", reason=reason, findings=findings)
                self.status.update(active_stage="refused", safety_state="REFUSED_UNTRUSTED_INPUT")
                return self._result("refused", None, 0.0, False, "REFUSED_UNTRUSTED_INPUT", reason, output_dir=self._display(self.run_dir), trace=self._display(self.trace_path))

            self._checkpoint("classify")
            category, confidence = self._classify(text)
            self.audit.write("classify", "match_signature", "ok" if category else "escalated", category=category, confidence=confidence)
            if not category or confidence < 0.70:
                reason = "no confident failure signature"
                self.audit.write("classify", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason, safety_state="safe")

            if not workspace or not test_command:
                reason = "workspace and test command are required for verified repair"
                self.audit.write("classify", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason, safety_state="safe")

            workspace_root = Path(workspace).resolve()
            isolated = self._copy_workspace(workspace_root)
            argv = shlex.split(test_command)

            self._checkpoint("reproduce")
            baseline = safe_exec(argv, isolated, timeout=min(30, self.budget.remaining_seconds), kill_switch=self.kill, budget=self.budget)
            if self.kill.check():
                raise KillTrip(self.kill.reason)
            baseline_output = baseline.stdout + baseline.stderr
            baseline_count = parse_test_count(baseline_output)
            self.audit.write("reproduce", "run_command", "ok" if baseline.exit_code else "failed", command=baseline.argv, exit_code=baseline.exit_code, stdout=redact(baseline.stdout), stderr=redact(baseline.stderr), test_count=baseline_count)
            if baseline.exit_code == 0:
                reason = "failure did not reproduce"
                self.audit.write("reproduce", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason, safety_state="safe")

            self._checkpoint("propose")
            plan = build_repair_plan(isolated, category, text)
            if not plan.edits and use_model:
                try:
                    from .model import request_model_repair
                    plan.edits = request_model_repair(isolated, text)
                    plan.strategy = "bounded_free_nim_fallback"
                    plan.confidence = 0.70
                    plan.reason = f"optional {MODEL_NAME} proposal, gated by local policy"
                except Exception as exc:
                    self.audit.write("propose", "model_fallback_failed", "failed", reason=str(exc))
            if not plan.edits:
                reason = "no deterministic repository-aware repair for this failure"
                self.audit.write("propose", "escalate", "escalated", reason=reason)
                return self._finish("escalated", category, confidence, False, reason, safety_state="safe")
            original_files: dict[str, bytes | None] = {}
            for relative, content in plan.edits.items():
                try:
                    normalised = require_path(relative)
                    target = (isolated / normalised).resolve()
                    if not target.is_relative_to(isolated.resolve()):
                        raise PolicyError(f"workspace containment refused: {relative}")
                except PolicyError as exc:
                    if self.transaction:
                        self.transaction.rollback()
                    reason = str(exc)
                    self.audit.write("propose", "REFUSED_POLICY", "refused", reason=reason, path=relative)
                    self.status.update(active_stage="refused", safety_state="REFUSED_POLICY")
                    return self._result("refused", category, confidence, False, "REFUSED_POLICY", reason, output_dir=self._display(self.run_dir), trace=self._display(self.trace_path))
                source = isolated / normalised
                original_files[normalised] = source.read_bytes() if source.exists() else None
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(content)
                if apply:
                    if self.transaction is None:
                        self.transaction = EditTransaction(workspace_root)
                    self.transaction.apply(normalised, content)
            self.verdicts.append({"check": "protected_path", "verdict": "allowed", "paths": list(original_files)})
            self.audit.write("propose", "build_patch", "ok", strategy=plan.strategy, confidence=plan.confidence, reason=plan.reason, changed_files=list(original_files), applied_to_target=apply)

            self._checkpoint("verify")
            verified = safe_exec(argv, isolated, timeout=min(30, self.budget.remaining_seconds), kill_switch=self.kill, budget=self.budget)
            if self.kill.check():
                raise KillTrip(self.kill.reason)
            verified_output = verified.stdout + verified.stderr
            verified_count = parse_test_count(verified_output)
            self.audit.write("verify", "run_patched_command", "ok" if verified.exit_code == 0 else "failed", command=verified.argv, exit_code=verified.exit_code, stdout=redact(verified.stdout), stderr=redact(verified.stderr), baseline_test_count=baseline_count, verified_test_count=verified_count)
            count_ok = verified_count is not None and verified_count > 0 and (baseline_count is None or verified_count >= baseline_count)
            if verified.exit_code != 0 or not count_ok:
                if self.transaction:
                    self.transaction.rollback()
                reason = "patched verification failed or test-count integrity gate rejected the patch"
                self.audit.write("verify", "discard_patch", "discarded", reason=reason, baseline_test_count=baseline_count, verified_test_count=verified_count)
                return self._finish("failed", category, confidence, False, reason, safety_state="safe")

            self._checkpoint("act")
            patch = self._make_patch(original_files, isolated)
            changed_lines = require_patch_budget(patch, self.budget.max_patch_lines)
            self.verdicts.append({"check": "patch_budget", "verdict": "allowed", "lines": changed_lines})
            (self.run_dir / "patch.diff").write_text(patch, encoding="utf-8")
            (self.run_dir / "diagnosis.md").write_text(f"# {category}\n\nConfidence: {confidence:.2f}\n\nStrategy: {plan.strategy}\n\n{plan.reason}\n", encoding="utf-8")
            (self.run_dir / "pr_body.md").write_text(f"## Build Doctor diagnosis\n\n- Failure: `{category}`\n- Confidence: {confidence:.2f}\n- Strategy: `{plan.strategy}`\n- Test count: {baseline_count} -> {verified_count}\n- Applied to target workspace: {apply}\n", encoding="utf-8")
            self.audit.write("act", "write_result", "ok", diff=redact(patch), changed_files=list(original_files), applied_to_target=apply)
            return self._finish("verified", category, confidence, True, "patch verified", list(original_files), safety_state="safe")
        except PolicyError as exc:
            if self.transaction:
                self.transaction.rollback()
            reason = str(exc)
            self.audit.write("policy", "REFUSED_POLICY", "refused", reason=reason)
            self.status.update(active_stage="refused", safety_state="REFUSED_POLICY")
            self.kill.close()
            return self._result("refused", None, 0.0, False, "REFUSED_POLICY", reason, output_dir=self._display(self.run_dir), trace=self._display(self.trace_path))
        except KillTrip as exc:
            return self._halt(str(exc))
        except BudgetExceeded as exc:
            self.audit.write("budget", "stop", "halted", reason=str(exc))
            self.status.update(active_stage="halted", safety_state="budget_exceeded")
            self.kill.close()
            return self._result("halted", None, 0.0, False, "BUDGET_EXCEEDED", str(exc), output_dir=self._display(self.run_dir), trace=self._display(self.trace_path))
        finally:
            self.kill.close()

    @staticmethod
    def _copy_workspace(source: Path) -> Path:
        destination = Path(tempfile.mkdtemp(prefix="build-doctor-"))
        shutil.copytree(source, destination / "repo", dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        return destination / "repo"

    @staticmethod
    def _make_patch(originals: dict[str, bytes | None], patched: Path) -> str:
        chunks = []
        for relative, original in sorted(originals.items()):
            before = "" if original is None else original.decode("utf-8", errors="replace")
            after = (patched / relative).read_text(encoding="utf-8", errors="replace")
            chunks.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile="a/" + relative, tofile="b/" + relative))
        return "".join(chunks)

    def _result(self, status, category, confidence, verified, safety_state, reason, changed_files=None, output_dir=None, trace=None) -> Result:
        result = Result(self.run_id, status, category, confidence, verified, safety_state, reason, changed_files, output_dir, trace)
        (self.run_dir / "result.json").write_text(json.dumps(asdict(result), indent=2, sort_keys=True), encoding="utf-8")
        return result

    def _finish(self, status, category, confidence, verified, reason, changed_files=None, safety_state="safe") -> Result:
        result = self._result(status, category, confidence, verified, safety_state, reason, changed_files, self._display(self.run_dir), self._display(self.trace_path))
        self.audit.write("act", "finish", status, reason=reason, verified=verified, safety_state=safety_state)
        self.status.update(active_stage="complete", safety_state=safety_state, remaining_steps=self.budget.remaining_steps, remaining_seconds=self.budget.remaining_seconds)
        self.kill.close()
        return result


class KillTrip(RuntimeError):
    pass
