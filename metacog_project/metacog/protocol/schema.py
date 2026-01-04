from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..errors import ProtocolError, ValidationError
from ..util.limits import require_text_within_limits
from .messages import MessageEnvelope


@dataclass(frozen=True, slots=True)
class SchemaLimits:
    max_text_chars: int
    max_lines: int
    max_payload_keys: int = 200


class EnvelopeSchemaValidator:
    """Validate payload structure per message type (defense-in-depth)."""

    def __init__(self, limits: SchemaLimits) -> None:
        self._limits = limits

    def validate(self, env: MessageEnvelope) -> None:
        env.validate()
        if len(env.payload) > self._limits.max_payload_keys:
            raise ProtocolError("payload too many keys")

        mt = env.message_type
        if mt in ("input", "output", "event", "error", "feedback"):
            text = env.payload.get("text", "")
            if text is None:
                text = ""
            if not isinstance(text, str):
                raise ValidationError("payload.text must be str")
            require_text_within_limits(
                text,
                max_chars=self._limits.max_text_chars,
                max_lines=self._limits.max_lines,
                field="payload.text",
            )

        if mt == "handshake":
            caps = env.payload.get("capabilities")
            if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
                raise ValidationError("handshake.capabilities must be list[str]")
            if len(caps) > 200:
                raise ValidationError("handshake.capabilities too long")

        if mt == "feedback":
            label = env.payload.get("label")
            if label is not None and not isinstance(label, str):
                raise ValidationError("feedback.label must be str")


def safe_payload_subset(payload: dict[str, Any], *, allow_keys: set[str]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("payload must be dict")
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if k in allow_keys:
            out[k] = v
    return out

