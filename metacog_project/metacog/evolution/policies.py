from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from ..errors import ValidationError


OutputStrategy = Literal[
    "default",
    "structured_sections",
    "json_first",
    "compact",
]

ContextStrategy = Literal[
    "default",
    "summary_heavy",
    "recent_focus",
    "memory_first",
]

PlanningStrategy = Literal[
    "default",
    "strict_checklist",
    "risk_first",
    "minimal_plan",
]


@dataclass(frozen=True, slots=True)
class StrategyBundle:
    output: OutputStrategy = "default"
    context: ContextStrategy = "default"
    planning: PlanningStrategy = "default"

    def validate(self) -> None:
        if self.output not in ("default", "structured_sections", "json_first", "compact"):
            raise ValidationError("invalid output strategy")
        if self.context not in ("default", "summary_heavy", "recent_focus", "memory_first"):
            raise ValidationError("invalid context strategy")
        if self.planning not in ("default", "strict_checklist", "risk_first", "minimal_plan"):
            raise ValidationError("invalid planning strategy")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {"output": self.output, "context": self.context, "planning": self.planning}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "StrategyBundle":
        if not isinstance(d, dict):
            raise ValidationError("strategy bundle must be dict")
        b = StrategyBundle(
            output=str(d.get("output", "default")),  # type: ignore[arg-type]
            context=str(d.get("context", "default")),  # type: ignore[arg-type]
            planning=str(d.get("planning", "default")),  # type: ignore[arg-type]
        )
        b.validate()
        return b


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    bundle: StrategyBundle
    rationale: str
    confidence: float

    def validate(self) -> None:
        self.bundle.validate()
        if not isinstance(self.rationale, str):
            raise ValidationError("rationale must be str")
        if len(self.rationale) > 2000:
            raise ValidationError("rationale too long")
        if not isinstance(self.confidence, (float, int)):
            raise ValidationError("confidence must be float")
        c = float(self.confidence)
        if c < 0.0 or c > 1.0:
            raise ValidationError("confidence must be in [0,1]")

