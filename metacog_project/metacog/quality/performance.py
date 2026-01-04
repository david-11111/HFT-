from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable
import gc
import time
import tracemalloc

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class PerformanceSample:
    wall_ms: int
    cpu_ms: int
    tracemalloc_enabled: bool
    mem_current_bytes: int
    mem_peak_bytes: int
    gc_counts: tuple[int, int, int]
    exception_type: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "wall_ms": self.wall_ms,
            "cpu_ms": self.cpu_ms,
            "tracemalloc_enabled": self.tracemalloc_enabled,
            "mem_current_bytes": self.mem_current_bytes,
            "mem_peak_bytes": self.mem_peak_bytes,
            "gc_counts": list(self.gc_counts),
            "exception_type": self.exception_type,
        }


class PerformanceMonitor:
    """A small stdlib-only monitor for runtime and memory.

    It avoids global side effects:
    - Only starts tracemalloc if requested and not already tracing.
    - If it starts tracemalloc, it stops it on exit.
    """

    def __init__(self, *, enable_tracemalloc: bool = True) -> None:
        if not isinstance(enable_tracemalloc, bool):
            raise ValidationError("enable_tracemalloc must be bool")
        self._enable_tm = enable_tracemalloc
        self._tm_started = False
        self._t0 = 0.0
        self._c0 = 0.0
        self._exc: str | None = None

    def __enter__(self) -> "PerformanceMonitor":
        if self._enable_tm and not tracemalloc.is_tracing():
            tracemalloc.start(25)
            self._tm_started = True
        self._t0 = time.perf_counter()
        self._c0 = time.process_time()
        self._exc = None
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None:
            self._exc = getattr(exc_type, "__name__", str(exc_type))
        # Encourage timely cleanup of cyclic garbage.
        gc.collect()
        if self._tm_started and tracemalloc.is_tracing():
            tracemalloc.stop()
            self._tm_started = False

    def sample(self) -> PerformanceSample:
        wall_ms = int((time.perf_counter() - self._t0) * 1000)
        cpu_ms = int((time.process_time() - self._c0) * 1000)
        tm = tracemalloc.is_tracing()
        current, peak = (0, 0)
        if tm:
            current, peak = tracemalloc.get_traced_memory()
        counts = gc.get_count()
        return PerformanceSample(
            wall_ms=max(0, wall_ms),
            cpu_ms=max(0, cpu_ms),
            tracemalloc_enabled=tm,
            mem_current_bytes=int(current),
            mem_peak_bytes=int(peak),
            gc_counts=(int(counts[0]), int(counts[1]), int(counts[2])),
            exception_type=self._exc,
        )


def timed_call(fn: Callable[[], Any], *, enable_tracemalloc: bool = True) -> tuple[Any, PerformanceSample]:
    """Call `fn` and return (result, performance_sample)."""
    with PerformanceMonitor(enable_tracemalloc=enable_tracemalloc) as pm:
        result = fn()
        sample = pm.sample()
    return result, sample

