from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import math

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class CapabilityBoundary:
    name: str
    description: str
    supported: bool
    notes: str = ""

    def validate(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValidationError("boundary name must be non-empty str")
        if len(self.name) > 64:
            raise ValidationError("boundary name too long")
        if not isinstance(self.description, str):
            raise ValidationError("boundary description must be str")
        if not isinstance(self.supported, bool):
            raise ValidationError("boundary supported must be bool")
        if not isinstance(self.notes, str):
            raise ValidationError("boundary notes must be str")
        if len(self.notes) > 2000:
            raise ValidationError("boundary notes too long")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "name": self.name,
            "description": self.description,
            "supported": self.supported,
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class CapabilityScore:
    """A coarse, self-estimated capability score.

    - speed: higher means faster, in [0,1]
    - accuracy: higher means more reliable, in [0,1]
    - robustness: higher means better error tolerance, in [0,1]
    """

    speed: float
    accuracy: float
    robustness: float

    def validate(self) -> None:
        for k in ("speed", "accuracy", "robustness"):
            v = getattr(self, k)
            if not isinstance(v, (int, float)):
                raise ValidationError(f"{k} must be float")
            v = float(v)
            if v < 0.0 or v > 1.0:
                raise ValidationError(f"{k} must be in [0,1]")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {"speed": float(self.speed), "accuracy": float(self.accuracy), "robustness": float(self.robustness)}


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def score_from_benchmarks(*, ops_per_s: float, error_rate: float, timeout_rate: float) -> CapabilityScore:
    """Convert benchmark metrics into a capability score.

    This is intentionally conservative: any non-trivial error/timeout rate reduces accuracy/robustness sharply.
    """
    if not isinstance(ops_per_s, (int, float)) or ops_per_s < 0:
        raise ValidationError("ops_per_s must be non-negative float")
    if not isinstance(error_rate, (int, float)) or float(error_rate) < 0 or float(error_rate) > 1:
        raise ValidationError("error_rate must be in [0,1]")
    if not isinstance(timeout_rate, (int, float)) or float(timeout_rate) < 0 or float(timeout_rate) > 1:
        raise ValidationError("timeout_rate must be in [0,1]")

    ops = float(ops_per_s)
    # log-scale speed mapping: 10 ops/s -> ~0.5, 100 ops/s -> ~0.75, 1000 ops/s -> ~0.9
    speed = 1.0 - math.exp(-math.log10(1.0 + ops) / 2.0)
    # Accuracy is penalized by error rate
    accuracy = _clamp01(1.0 - (float(error_rate) * 1.8))
    # Robustness penalized by timeouts even more (timeouts often indicate overload).
    robustness = _clamp01(1.0 - (float(timeout_rate) * 2.2) - (float(error_rate) * 0.8))
    return CapabilityScore(speed=_clamp01(speed), accuracy=accuracy, robustness=robustness)

