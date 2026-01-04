from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
import time

from ..errors import BudgetExceededError, ValidationError


@dataclass(frozen=True, slots=True)
class CircuitBreakerConfig:
    failure_window_s: float = 30.0
    max_failures: int = 5
    open_timeout_s: float = 20.0

    def validate(self) -> None:
        if not isinstance(self.failure_window_s, (float, int)) or float(self.failure_window_s) <= 0:
            raise ValidationError("failure_window_s must be positive float")
        if not isinstance(self.max_failures, int) or self.max_failures <= 0 or self.max_failures > 10_000:
            raise ValidationError("max_failures out of range")
        if not isinstance(self.open_timeout_s, (float, int)) or float(self.open_timeout_s) <= 0:
            raise ValidationError("open_timeout_s must be positive float")


class CircuitBreaker:
    """A simple circuit breaker to protect stability under repeated failures."""

    def __init__(self, cfg: CircuitBreakerConfig | None = None) -> None:
        self._cfg = cfg or CircuitBreakerConfig()
        self._cfg.validate()
        self._lock = RLock()
        self._failures: list[float] = []
        self._open_until: float = 0.0

    def _now(self) -> float:
        return time.monotonic()

    def allow(self) -> None:
        with self._lock:
            now = self._now()
            if now < self._open_until:
                raise BudgetExceededError("circuit open: too many recent failures")
            self._prune_locked(now)

    def record_success(self) -> None:
        with self._lock:
            # On success, decay failure history.
            now = self._now()
            self._prune_locked(now)
            if self._failures:
                self._failures = self._failures[-max(0, len(self._failures) - 1) :]

    def record_failure(self) -> None:
        with self._lock:
            now = self._now()
            self._prune_locked(now)
            self._failures.append(now)
            if len(self._failures) >= self._cfg.max_failures:
                self._open_until = now + float(self._cfg.open_timeout_s)

    def state(self) -> dict:
        with self._lock:
            now = self._now()
            self._prune_locked(now)
            return {
                "failures_in_window": len(self._failures),
                "open": now < self._open_until,
                "open_remaining_s": max(0.0, self._open_until - now),
            }

    def _prune_locked(self, now: float) -> None:
        window = float(self._cfg.failure_window_s)
        self._failures = [t for t in self._failures if (now - t) <= window]

