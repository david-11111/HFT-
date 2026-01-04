from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal
import time
import uuid

from ..errors import ValidationError


IntentType = Literal["question", "request", "instruction", "chat", "unknown"]
IntentStatus = Literal["open", "in_progress", "blocked", "done", "canceled"]


@dataclass(slots=True)
class Intent:
    intent_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    intent_type: IntentType = "unknown"
    summary: str = ""
    status: IntentStatus = "open"
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    updated_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    confidence: float = 0.0
    tags: set[str] = field(default_factory=set)

    def validate(self) -> None:
        if not isinstance(self.intent_id, str) or not self.intent_id:
            raise ValidationError("intent_id must be non-empty str")
        if self.intent_type not in ("question", "request", "instruction", "chat", "unknown"):
            raise ValidationError("invalid intent_type")
        if not isinstance(self.summary, str):
            raise ValidationError("summary must be str")
        if self.status not in ("open", "in_progress", "blocked", "done", "canceled"):
            raise ValidationError("invalid status")
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")
        if not isinstance(self.updated_at_ms, int) or self.updated_at_ms <= 0:
            raise ValidationError("updated_at_ms must be positive int")
        if not isinstance(self.confidence, (float, int)):
            raise ValidationError("confidence must be float")
        self.confidence = float(self.confidence)
        if self.confidence < 0.0 or self.confidence > 1.0:
            raise ValidationError("confidence must be in [0,1]")
        if not isinstance(self.tags, set):
            raise ValidationError("tags must be set")
        if any((not isinstance(t, str) or not t or len(t) > 64) for t in self.tags):
            raise ValidationError("invalid tag in tags")

