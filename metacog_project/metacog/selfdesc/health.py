from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import os
import sys
import time
import threading
import tracemalloc

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class HealthSnapshot:
    ts_ms: int
    pid: int
    thread_count: int
    uptime_ms: int
    tracemalloc_enabled: bool
    current_mem_bytes: int
    peak_mem_bytes: int
    open_files_hint: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "pid": self.pid,
            "thread_count": self.thread_count,
            "uptime_ms": self.uptime_ms,
            "tracemalloc_enabled": self.tracemalloc_enabled,
            "current_mem_bytes": self.current_mem_bytes,
            "peak_mem_bytes": self.peak_mem_bytes,
            "open_files_hint": self.open_files_hint,
        }


class HealthMonitor:
    """Runtime health/telemetry that stays portable and bounded.

    Notes:
    - Uses stdlib only; does not depend on psutil.
    - open_files_hint is best-effort on Windows (may be None).
    """

    def __init__(self, *, enable_tracemalloc: bool = True) -> None:
        if not isinstance(enable_tracemalloc, bool):
            raise ValidationError("enable_tracemalloc must be bool")
        self._enable_tm = enable_tracemalloc
        self._start_monotonic = time.monotonic()
        self._tm_started = False
        if self._enable_tm and not tracemalloc.is_tracing():
            tracemalloc.start(25)
            self._tm_started = True

    def close(self) -> None:
        if self._tm_started and tracemalloc.is_tracing():
            tracemalloc.stop()
            self._tm_started = False

    def snapshot(self) -> HealthSnapshot:
        now_ms = int(time.time() * 1000)
        uptime_ms = int((time.monotonic() - self._start_monotonic) * 1000)
        tm = tracemalloc.is_tracing()
        current, peak = (0, 0)
        if tm:
            current, peak = tracemalloc.get_traced_memory()
        open_files_hint = self._open_files_hint()
        return HealthSnapshot(
            ts_ms=now_ms,
            pid=os.getpid(),
            thread_count=threading.active_count(),
            uptime_ms=uptime_ms,
            tracemalloc_enabled=tm,
            current_mem_bytes=int(current),
            peak_mem_bytes=int(peak),
            open_files_hint=open_files_hint,
        )

    def _open_files_hint(self) -> int | None:
        # Best-effort: On Unix we could inspect /proc/self/fd, but keep cross-platform.
        # Provide a conservative hint on CPython by checking number of open file objects tracked by GC.
        try:
            # Avoid importing gc unless needed.
            import gc
            import io

            n = 0
            for obj in gc.get_objects():
                if isinstance(obj, io.IOBase) and not obj.closed:
                    n += 1
                    if n > 100_000:
                        return n
            return n
        except Exception:
            return None

