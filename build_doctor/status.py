"""Atomic live status heartbeat."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .audit import utc_now


class LiveStatus:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = {
            "updated_at": utc_now(),
            "run_id": None,
            "active_stage": "idle",
            "remaining_steps": 0,
            "remaining_seconds": 0,
            "guardrail_verdicts": [],
            "safety_state": "safe",
            "trace": None,
        }

    def update(self, **fields):
        self.data.update(fields)
        self.data["updated_at"] = utc_now()
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)

    def read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))
