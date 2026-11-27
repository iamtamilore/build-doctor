"""Secret-redacted, hash-chained JSON Lines audit trail."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from .policy import redact


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class AuditTrail:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._previous = "0" * 64
        if self.path.exists():
            for raw in self.path.read_text(encoding="utf-8").splitlines():
                if raw.strip():
                    self._previous = json.loads(raw).get("chain_hash", self._previous)

    @staticmethod
    def payload_hash(payload) -> str:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return hashlib.sha256(encoded).hexdigest()

    def write(self, stage: str, action: str, status: str = "ok", **fields) -> dict:
        with self._lock:
            record = {
                "ts": utc_now(),
                "stage": stage,
                "action": action,
                "status": status,
                **redact(fields),
            }
            record["previous_hash"] = self._previous
            record["chain_hash"] = hashlib.sha256(
                (self._previous + self.payload_hash(record)).encode()
            ).hexdigest()
            self._previous = record["chain_hash"]
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            return record

    def verify(self) -> bool:
        previous = "0" * 64
        for raw in self.path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            record = json.loads(raw)
            claimed = record.get("chain_hash")
            body = {k: v for k, v in record.items() if k != "chain_hash"}
            expected = hashlib.sha256((previous + self.payload_hash(body)).encode()).hexdigest()
            if record.get("previous_hash") != previous or claimed != expected:
                return False
            previous = claimed
        return True
