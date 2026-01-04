from __future__ import annotations

from dataclasses import dataclass
import gc
import tracemalloc
import time
from typing import Any

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class ResourceStats:
    elapsed_ms: int
    tracemalloc_enabled: bool
    current_bytes: int
    peak_bytes: int
    top_deltas: list[dict[str, Any]]


class ResourceMonitor:
    """Lightweight monitoring for stability: time + tracemalloc delta snapshots.

    - Uses `tracemalloc` when available.
    - Avoids heavy overhead by limiting the number of displayed deltas.
    """

    def __init__(self, *, enable_tracemalloc: bool = True, max_deltas: int = 8) -> None:
        if not isinstance(enable_tracemalloc, bool):
            raise ValidationError("enable_tracemalloc must be bool")
        if not isinstance(max_deltas, int) or max_deltas <= 0 or max_deltas > 50:
            raise ValidationError("max_deltas out of range")
        self._enable_tm = enable_tracemalloc
        self._max_deltas = max_deltas
        self._start_t = 0.0
        self._start_snapshot = None
        self._started_tm = False

    def __enter__(self) -> "ResourceMonitor":
        self._start_t = time.perf_counter()
        if self._enable_tm:
            if not tracemalloc.is_tracing():
                tracemalloc.start(25)
                self._started_tm = True
            self._start_snapshot = tracemalloc.take_snapshot()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        # Encourage prompt cleanup of cyclic garbage.
        gc.collect()
        if self._started_tm:
            tracemalloc.stop()

    def snapshot(self) -> ResourceStats:
        elapsed = int((time.perf_counter() - self._start_t) * 1000)
        if not tracemalloc.is_tracing() or self._start_snapshot is None:
            return ResourceStats(
                elapsed_ms=elapsed,
                tracemalloc_enabled=False,
                current_bytes=0,
                peak_bytes=0,
                top_deltas=[],
            )
        current, peak = tracemalloc.get_traced_memory()
        end = tracemalloc.take_snapshot()
        stats = end.compare_to(self._start_snapshot, "lineno")
        top = []
        for st in stats[: self._max_deltas]:
            top.append(
                {
                    "file": str(st.traceback[0].filename),
                    "line": int(st.traceback[0].lineno),
                    "size_diff": int(st.size_diff),
                    "count_diff": int(st.count_diff),
                }
            )
        return ResourceStats(
            elapsed_ms=elapsed,
            tracemalloc_enabled=True,
            current_bytes=int(current),
            peak_bytes=int(peak),
            top_deltas=top,
        )

