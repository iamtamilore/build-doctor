"""Budget ceilings enforced outside any model."""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Budget:
    max_steps: int = 40
    max_retries: int = 2
    max_seconds: int = 300
    max_cost_usd: float = 0.0
    max_patch_lines: int = 120
    started: float = 0.0
    steps: int = 0
    retries: int = 0
    cost_usd: float = 0.0

    def __post_init__(self):
        self.started = time.monotonic()

    @property
    def remaining_steps(self) -> int:
        return max(0, self.max_steps - self.steps)

    @property
    def remaining_seconds(self) -> int:
        return max(0, int(self.max_seconds - (time.monotonic() - self.started)))

    def consume_step(self):
        self.steps += 1
        if self.steps > self.max_steps:
            raise BudgetExceeded("step budget exceeded")

    def consume_retry(self):
        self.retries += 1
        if self.retries > self.max_retries:
            raise BudgetExceeded("retry budget exceeded")

    def require_time(self):
        if self.remaining_seconds <= 0:
            raise BudgetExceeded("wall-clock budget exceeded")

    def require_cost(self):
        if self.cost_usd > self.max_cost_usd:
            raise BudgetExceeded("cost budget exceeded")


class BudgetExceeded(RuntimeError):
    pass
