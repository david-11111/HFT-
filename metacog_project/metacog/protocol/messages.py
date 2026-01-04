from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Literal
import time
import uuid

from ..errors import ProtocolError, ValidationError
from ..util.safe_json import dumps_canonical
from ..util.hashing import sha256_hex


MessageRole = Literal["user", "agent", "system"]
MessageType = Literal["handshake", "input", "output", "event", "error", "feedback"]


def _require_str(name: str, value: Any, *, max_len: int = 2000) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be str")
    if not value:
        raise ValidationError(f"{name} must be non-empty")
    if len(value) > max_len:
        raise ValidationError(f"{name} too long")
    return value


def _require_role(value: Any) -> MessageRole:
    if value not in ("user", "agent", "system"):
        raise ValidationError("invalid role")
    return value  # type: ignore[return-value]


def _require_type(value: Any) -> MessageType:
    if value not in ("handshake", "input", "output", "event", "error", "feedback"):
        raise ValidationError("invalid message type")
    return value  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class MessageEnvelope:
    """Protocol envelope with stable audit fields."""

    protocol_version: str
    message_type: MessageType
    role: MessageRole
    message_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    payload: dict[str, Any] = field(default_factory=dict)
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def validate(self) -> None:
        _require_str("protocol_version", self.protocol_version, max_len=64)
        _require_type(self.message_type)
        _require_role(self.role)
        _require_str("message_id", self.message_id, max_len=128)
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")
        _require_str("trace_id", self.trace_id, max_len=128)
        if not isinstance(self.payload, dict):
            raise ValidationError("payload must be object")

    def canonical_payload(self) -> str:
        return dumps_canonical(self.payload)

    def audit_hash(self) -> str:
        base = {
            "protocol_version": self.protocol_version,
            "message_type": self.message_type,
            "role": self.role,
            "message_id": self.message_id,
            "created_at_ms": self.created_at_ms,
            "trace_id": self.trace_id,
            "payload": self.payload,
        }
        return sha256_hex(dumps_canonical(base))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(value: dict[str, Any]) -> "MessageEnvelope":
        if not isinstance(value, dict):
            raise ProtocolError("envelope must be object")
        env = MessageEnvelope(
            protocol_version=str(value.get("protocol_version", "")),
            message_type=_require_type(value.get("message_type")),
            role=_require_role(value.get("role")),
            message_id=str(value.get("message_id", "")),
            created_at_ms=int(value.get("created_at_ms", 0)),
            payload=value.get("payload") if isinstance(value.get("payload"), dict) else {},
            trace_id=str(value.get("trace_id", "")),
        )
        env.validate()
        return env

