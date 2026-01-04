from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time

from ..errors import ValidationError
from .messages import MessageEnvelope


@dataclass(frozen=True, slots=True)
class StateSync:
    """Helpers to build state sync messages between layers."""

    protocol_version: str

    def validate(self) -> None:
        if not isinstance(self.protocol_version, str) or not self.protocol_version:
            raise ValidationError("protocol_version must be non-empty str")

    def make_state(self, *, role: str, state: dict[str, Any], trace_id: str = "") -> MessageEnvelope:
        self.validate()
        if role not in ("system", "agent", "user"):
            raise ValidationError("role must be system|agent|user")
        if not isinstance(state, dict):
            raise ValidationError("state must be dict")
        payload = {
            "text": "state_sync",
            "state": state,
            "ts_ms": int(time.time() * 1000),
        }
        env = MessageEnvelope(
            protocol_version=self.protocol_version,
            message_type="event",
            role=role,  # type: ignore[arg-type]
            payload=payload,
            trace_id=trace_id or "",
        )
        env.validate()
        return env

    def make_error(self, *, role: str, error_code: str, message: str, trace_id: str = "") -> MessageEnvelope:
        self.validate()
        if not isinstance(error_code, str) or not error_code or len(error_code) > 80:
            raise ValidationError("error_code invalid")
        if not isinstance(message, str):
            raise ValidationError("message must be str")
        payload = {"text": "error", "error_code": error_code, "message": message[:4000]}
        env = MessageEnvelope(
            protocol_version=self.protocol_version,
            message_type="error",
            role=role,  # type: ignore[arg-type]
            payload=payload,
            trace_id=trace_id or "",
        )
        env.validate()
        return env

