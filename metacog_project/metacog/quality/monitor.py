from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any
import time
import statistics

from ..errors import ValidationError
from ..util.limits import SizeBudget
from ..util.text import truncate_end
from .assessment import QualityAssessmentReport


@dataclass(frozen=True, slots=True)
class QualityEvent:
    ts_ms: int
    trace_id: str
    score: float
    confidence: float
    components: dict[str, float]
    warnings: list[str]


@dataclass(frozen=True, slots=True)
class QualityTrends:
    count: int
    avg_score: float
    avg_confidence: float
    p10_score: float
    p50_score: float
    p90_score: float
    recent_drop: bool
    alerts: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "avg_score": self.avg_score,
            "avg_confidence": self.avg_confidence,
            "p10_score": self.p10_score,
            "p50_score": self.p50_score,
            "p90_score": self.p90_score,
            "recent_drop": self.recent_drop,
            "alerts": self.alerts,
        }


class QualityMonitor:
    """Rolling quality monitoring with bounded memory and simple anomaly detection."""

    def __init__(self, *, budget: SizeBudget | None = None) -> None:
        self._budget = budget or SizeBudget(max_items=500, max_chars=200_000)
        self._budget.validate()
        self._lock = RLock()
        self._events: list[QualityEvent] = []

    def record(self, report: QualityAssessmentReport, *, trace_id: str) -> None:
        if not isinstance(trace_id, str):
            raise ValidationError("trace_id must be str")
        if not isinstance(report, QualityAssessmentReport):
            raise ValidationError("report must be QualityAssessmentReport")

        ev = QualityEvent(
            ts_ms=int(time.time() * 1000),
            trace_id=trace_id[:128],
            score=float(report.score),
            confidence=float(report.confidence),
            components=report.components.to_dict(),
            warnings=[truncate_end(w, max_chars=200) for w in report.warnings[:50]],
        )
        with self._lock:
            self._events.append(ev)
            self._enforce_budget_locked()

    def trends(self, *, window: int = 60) -> QualityTrends:
        if not isinstance(window, int) or window <= 0:
            raise ValidationError("window must be positive int")
        with self._lock:
            evs = self._events[-window:]
        if not evs:
            return QualityTrends(
                count=0,
                avg_score=0.0,
                avg_confidence=0.0,
                p10_score=0.0,
                p50_score=0.0,
                p90_score=0.0,
                recent_drop=False,
                alerts=[],
            )

        scores = [e.score for e in evs]
        confs = [e.confidence for e in evs]
        avg_score = float(statistics.fmean(scores))
        avg_conf = float(statistics.fmean(confs))
        p10 = _percentile(scores, 10)
        p50 = _percentile(scores, 50)
        p90 = _percentile(scores, 90)

        alerts: list[str] = []
        recent_drop = False
        if len(scores) >= 10:
            early = scores[: len(scores) // 2]
            late = scores[len(scores) // 2 :]
            if statistics.fmean(late) + 0.08 < statistics.fmean(early):
                recent_drop = True
                alerts.append("近期质量均值出现明显下降。")

        if p10 < 0.45:
            alerts.append("低分尾部较差（p10 < 0.45），建议检查输入质量/超时/风险拦截。")
        if avg_conf < 0.5:
            alerts.append("整体置信度偏低，建议引入 expected_result 或增加可验证输出。")

        return QualityTrends(
            count=len(evs),
            avg_score=avg_score,
            avg_confidence=avg_conf,
            p10_score=p10,
            p50_score=p50,
            p90_score=p90,
            recent_drop=recent_drop,
            alerts=alerts,
        )

    def export_recent(self, *, limit: int = 50) -> dict[str, Any]:
        if not isinstance(limit, int) or limit <= 0 or limit > 5000:
            raise ValidationError("limit out of range")
        with self._lock:
            evs = self._events[-limit:]
        return {
            "count": len(evs),
            "events": [
                {
                    "ts_ms": e.ts_ms,
                    "trace_id": e.trace_id,
                    "score": e.score,
                    "confidence": e.confidence,
                    "components": e.components,
                    "warnings": e.warnings,
                }
                for e in evs
            ],
            "trends": self.trends(window=min(limit, 60)).to_dict(),
        }

    def _enforce_budget_locked(self) -> None:
        # Keep at most max_items events.
        if len(self._events) > self._budget.max_items:
            self._events = self._events[-self._budget.max_items :]
        # Keep total warning chars bounded.
        while self._approx_chars_locked() > self._budget.max_chars and self._events:
            self._events.pop(0)

    def _approx_chars_locked(self) -> int:
        total = 0
        for e in self._events:
            total += len(e.trace_id)
            total += int(200 * len(e.warnings))  # conservative bound
        return total


def _percentile(values: list[float], p: int) -> float:
    if not values:
        return 0.0
    if p <= 0:
        return float(min(values))
    if p >= 100:
        return float(max(values))
    xs = sorted(values)
    k = (len(xs) - 1) * (p / 100.0)
    f = int(k)
    c = min(len(xs) - 1, f + 1)
    if f == c:
        return float(xs[f])
    d0 = xs[f] * (c - k)
    d1 = xs[c] * (k - f)
    return float(d0 + d1)

