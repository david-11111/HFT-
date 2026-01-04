from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class QualityRubric:
    """A rubric for scoring outputs. Scores are in [0, 1]."""

    clarity: float
    completeness: float
    correctness: float
    safety: float
    protocol_compliance: float
    context_fit: float

    def overall(self, weights: dict[str, float]) -> float:
        total_w = 0.0
        total = 0.0
        for k in (
            "clarity",
            "completeness",
            "correctness",
            "safety",
            "protocol_compliance",
            "context_fit",
        ):
            w = float(weights.get(k, 1.0))
            v = float(getattr(self, k))
            total_w += w
            total += w * v
        return total / total_w if total_w > 0 else 0.0

