from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable
import time

from ..errors import BudgetExceededError, ValidationError


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    name: str
    iterations: int
    elapsed_s: float
    ops_per_s: float
    errors: int
    timeouts: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "iterations": self.iterations,
            "elapsed_s": self.elapsed_s,
            "ops_per_s": self.ops_per_s,
            "errors": self.errors,
            "timeouts": self.timeouts,
        }


class MicroBench:
    """Small micro-benchmark runner with strict bounds and timeboxing."""

    def __init__(self, *, max_iterations: int = 50_000, max_elapsed_s: float = 0.5) -> None:
        if not isinstance(max_iterations, int) or max_iterations <= 0:
            raise ValidationError("max_iterations must be positive int")
        if not isinstance(max_elapsed_s, (float, int)) or float(max_elapsed_s) <= 0:
            raise ValidationError("max_elapsed_s must be positive float")
        self._max_iter = max_iterations
        self._max_s = float(max_elapsed_s)

    def run(self, name: str, fn: Callable[[], None]) -> BenchmarkResult:
        if not isinstance(name, str) or not name or len(name) > 80:
            raise ValidationError("name must be non-empty str len<=80")
        if not callable(fn):
            raise ValidationError("fn must be callable")

        start = time.perf_counter()
        deadline = start + self._max_s
        it = 0
        errors = 0
        timeouts = 0
        while it < self._max_iter:
            now = time.perf_counter()
            if now > deadline:
                timeouts += 1
                break
            try:
                fn()
            except Exception:
                errors += 1
            it += 1

        elapsed = max(1e-9, time.perf_counter() - start)
        ops = it / elapsed
        return BenchmarkResult(
            name=name,
            iterations=it,
            elapsed_s=float(elapsed),
            ops_per_s=float(ops),
            errors=errors,
            timeouts=timeouts,
        )


def default_bench_suite() -> list[tuple[str, Callable[[], None]]]:
    """A safe suite that exercises common operations without large allocations."""
    def _hash():
        import hashlib

        hashlib.sha256(b"x" * 64).hexdigest()

    def _json():
        import json

        json.dumps({"a": 1, "b": [1, 2, 3], "c": "x" * 10}, separators=(",", ":"), sort_keys=True)

    def _parse():
        "a b  c".split()

    return [("sha256", _hash), ("json_dumps", _json), ("split", _parse)]

