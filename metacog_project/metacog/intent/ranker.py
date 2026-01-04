from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import math

from ..errors import ValidationError
from ..util.text import estimate_tokens
from .extractor import IntentCandidate


@dataclass(frozen=True, slots=True)
class RankedIntent:
    candidate: IntentCandidate
    priority: float
    confidence_hint: float
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate.to_dict(),
            "priority": float(self.priority),
            "confidence_hint": float(self.confidence_hint),
            "rationale": self.rationale,
        }


class IntentRanker:
    """Assign a priority score to each intent candidate.

    Priority in [0,1], higher means "handle sooner".
    """

    def rank(self, candidates: list[IntentCandidate]) -> list[RankedIntent]:
        if not isinstance(candidates, list) or not all(isinstance(c, IntentCandidate) for c in candidates):
            raise ValidationError("candidates must be list[IntentCandidate]")
        ranked: list[RankedIntent] = []
        for c in candidates:
            p, conf, why = self._score(c)
            ranked.append(RankedIntent(candidate=c, priority=p, confidence_hint=conf, rationale=why))
        ranked.sort(key=lambda x: x.priority, reverse=True)
        return ranked

    def _score(self, c: IntentCandidate) -> tuple[float, float, str]:
        text = c.text
        # More explicit constraints -> higher confidence.
        constraint_strength = min(1.0, 0.08 * len(c.constraints.keywords))
        deliverable_strength = min(1.0, 0.06 * len(c.constraints.deliverables))
        pr = float(c.constraints.priority_signal)
        safety = 0.15 if c.constraints.has_safety_constraints else 0.0

        # Very short candidates can be ambiguous -> lower confidence.
        toks = estimate_tokens(text)
        length_penalty = 0.0
        if toks < 10:
            length_penalty = 0.18
        elif toks < 25:
            length_penalty = 0.08

        priority = 0.35 + 0.35 * pr + 0.15 * deliverable_strength + safety
        priority += 0.15 * constraint_strength
        priority = max(0.0, min(1.0, priority - 0.12 * length_penalty))

        conf = 0.45 + 0.3 * constraint_strength + 0.2 * deliverable_strength - length_penalty
        if c.constraints.has_safety_constraints:
            conf += 0.05
        conf = max(0.0, min(1.0, conf))

        why = f"pr={pr:.2f}, constraints={len(c.constraints.keywords)}, deliverables={len(c.constraints.deliverables)}"
        return priority, conf, why


def softmax_priorities(ranked: list[RankedIntent], *, temperature: float = 0.7) -> list[float]:
    if not isinstance(ranked, list) or not all(isinstance(r, RankedIntent) for r in ranked):
        raise ValidationError("ranked must be list[RankedIntent]")
    if not isinstance(temperature, (float, int)) or float(temperature) <= 0:
        raise ValidationError("temperature must be positive float")
    temp = float(temperature)
    xs = [math.exp(r.priority / temp) for r in ranked]
    s = sum(xs)
    if s <= 0:
        return [1.0 / max(1, len(ranked)) for _ in ranked]
    return [x / s for x in xs]

