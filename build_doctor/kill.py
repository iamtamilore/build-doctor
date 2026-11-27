"""Kill-switch tripwires and working-tree rollback."""
from __future__ import annotations

import os
import signal
import threading
from pathlib import Path


class KillSwitch:
    def __init__(self, repo_root: Path, run_dir: Path | None = None):
        self.repo_root = Path(repo_root)
        self.run_dir = Path(run_dir) if run_dir else None
        self.tripped = threading.Event()
        self.reason = ""
        self._previous_handlers = {}
        for sig in (signal.SIGINT, signal.SIGTERM):
            self._previous_handlers[sig] = signal.getsignal(sig)
            signal.signal(sig, self._handle_signal)

    def _handle_signal(self, signum, _frame):
        self.reason = f"signal:{signal.Signals(signum).name}"
        self.tripped.set()

    def check(self) -> bool:
        if self.tripped.is_set():
            return True
        candidates = [self.repo_root / "KILL_SWITCH"]
        if self.run_dir:
            candidates.append(self.run_dir / "KILL_SWITCH")
        for candidate in candidates:
            if candidate.exists():
                self.reason = f"file:{candidate}"
                self.tripped.set()
                return True
        if os.environ.get("BUILD_DOCTOR_KILL") == "1":
            self.reason = "env:BUILD_DOCTOR_KILL"
            self.tripped.set()
            return True
        return False

    def close(self):
        for sig, handler in self._previous_handlers.items():
            signal.signal(sig, handler)


class EditTransaction:
    """Captures bytes so unverified working-tree edits can be restored."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.originals: dict[Path, bytes | None] = {}

    def apply(self, relative: str, content: bytes) -> None:
        target = self.root / relative
        if target not in self.originals:
            self.originals[target] = target.read_bytes() if target.exists() else None
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def rollback(self) -> list[str]:
        restored = []
        for target, original in reversed(list(self.originals.items())):
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(original)
            restored.append(str(target.relative_to(self.root)))
        return restored
