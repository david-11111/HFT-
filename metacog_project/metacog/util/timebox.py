from __future__ import annotations

import time
from dataclasses import dataclass

from ..errors import BudgetExceededError, ValidationError


@dataclass(frozen=True, slots=True)
class Deadline:
    """A monotonic-clock deadline for soft time budgeting."""

    deadline_s: float

    @staticmethod
    def from_timeout(timeout_s: float) -> "Deadline":
        if not isinstance(timeout_s, (float, int)):
            raise ValidationError("timeout_s must be float")
        timeout_s = float(timeout_s)
        if timeout_s <= 0:
            raise ValidationError("timeout_s must be > 0")
        return Deadline(time.monotonic() + timeout_s)

    def remaining_s(self) -> float:
        return self.deadline_s - time.monotonic()

    def check(self, *, hint: str = "") -> None:
        if time.monotonic() > self.deadline_s:
            msg = "soft timeout exceeded"
            if hint:
                msg += f": {hint}"
            raise BudgetExceededError(msg)

