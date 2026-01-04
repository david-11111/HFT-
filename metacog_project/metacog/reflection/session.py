from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator
from contextlib import contextmanager
from threading import RLock
import time
import traceback

from ..errors import ValidationError
from ..util.text import truncate_end


@dataclass(frozen=True, slots=True)
class StepRecord:
    name: str
    start_ms: int
    end_ms: int
    ok: bool
    notes: str

    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    name: str
    rationale: str
    confidence: float
    ts_ms: int


@dataclass(frozen=True, slots=True)
class ErrorRecord:
    step: str
    error_type: str
    message: str
    ts_ms: int
    traceback_preview: str


@dataclass(slots=True)
class ProcessingSession:
    """A bounded processing session for self-reflection."""

    session_id: str
    created_at_ms: int
    steps: list[StepRecord] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    errors: list[ErrorRecord] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    max_steps: int = 120
    max_decisions: int = 120
    max_errors: int = 80
    _lock: RLock = field(default_factory=RLock, init=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.session_id, str) or not self.session_id:
            raise ValidationError("session_id must be non-empty str")
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")

    def add_decision(self, name: str, rationale: str, *, confidence: float) -> None:
        if not isinstance(name, str) or not name or len(name) > 80:
            raise ValidationError("decision name invalid")
        if not isinstance(rationale, str):
            raise ValidationError("rationale must be str")
        if not isinstance(confidence, (float, int)):
            raise ValidationError("confidence must be float")
        c = float(confidence)
        if c < 0.0 or c > 1.0:
            raise ValidationError("confidence must be in [0,1]")
        rec = DecisionRecord(
            name=name,
            rationale=truncate_end(rationale, max_chars=800),
            confidence=c,
            ts_ms=int(time.time() * 1000),
        )
        with self._lock:
            self.decisions.append(rec)
            if len(self.decisions) > self.max_decisions:
                self.decisions = self.decisions[-self.max_decisions :]

    def record_error(self, step: str, exc: BaseException) -> None:
        if not isinstance(step, str) or not step:
            step = "unknown"
        et = type(exc).__name__
        msg = truncate_end(str(exc), max_chars=800)
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        tb_prev = truncate_end(tb, max_chars=1400)
        rec = ErrorRecord(
            step=step[:120],
            error_type=et[:80],
            message=msg,
            ts_ms=int(time.time() * 1000),
            traceback_preview=tb_prev,
        )
        with self._lock:
            self.errors.append(rec)
            if len(self.errors) > self.max_errors:
                self.errors = self.errors[-self.max_errors :]

    @contextmanager
    def step(self, name: str, *, notes: str = "") -> Iterator[None]:
        if not isinstance(name, str) or not name:
            raise ValidationError("step name must be non-empty str")
        start = int(time.time() * 1000)
        ok = True
        try:
            yield
        except Exception as e:
            ok = False
            self.record_error(name, e)
            raise
        finally:
            end = int(time.time() * 1000)
            rec = StepRecord(
                name=name[:120],
                start_ms=start,
                end_ms=end,
                ok=ok,
                notes=truncate_end(notes, max_chars=600),
            )
            with self._lock:
                self.steps.append(rec)
                if len(self.steps) > self.max_steps:
                    self.steps = self.steps[-self.max_steps :]

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_id": self.session_id,
                "created_at_ms": self.created_at_ms,
                "metadata": dict(self.metadata),
                "steps": [
                    {
                        "name": s.name,
                        "ok": s.ok,
                        "duration_ms": s.duration_ms(),
                        "notes": s.notes,
                    }
                    for s in self.steps[-80:]
                ],
                "decisions": [
                    {
                        "name": d.name,
                        "rationale": d.rationale,
                        "confidence": d.confidence,
                        "ts_ms": d.ts_ms,
                    }
                    for d in self.decisions[-80:]
                ],
                "errors": [
                    {
                        "step": e.step,
                        "error_type": e.error_type,
                        "message": e.message,
                        "ts_ms": e.ts_ms,
                        "traceback_preview": e.traceback_preview,
                    }
                    for e in self.errors[-40:]
                ],
            }
