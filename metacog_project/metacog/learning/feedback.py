from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal
import time

from ..errors import ValidationError


FeedbackLabel = Literal["good", "bad", "unsafe", "incomplete", "incorrect", "unclear"]


@dataclass(frozen=True, slots=True)
class Feedback:
    label: FeedbackLabel
    note: str = ""
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))

    def validate(self) -> None:
        if self.label not in ("good", "bad", "unsafe", "incomplete", "incorrect", "unclear"):
            raise ValidationError("invalid feedback label")
        if not isinstance(self.note, str):
            raise ValidationError("note must be str")
        if len(self.note) > 4000:
            raise ValidationError("note too long")
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")

