from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import MetacogConfig
from ..errors import ProtocolError, ValidationError
from ..util.safe_json import loads_limited, dumps_canonical
from .messages import MessageEnvelope
from .schema import EnvelopeSchemaValidator, SchemaLimits


@dataclass(frozen=True, slots=True)
class Protocol:
    config: MetacogConfig
    _schema: EnvelopeSchemaValidator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.config.validate()
        object.__setattr__(
            self,
            "_schema",
            EnvelopeSchemaValidator(
                SchemaLimits(
                    max_text_chars=self.config.safety.max_text_chars,
                    max_lines=self.config.safety.max_lines,
                )
            ),
        )

    def encode(self, env: MessageEnvelope) -> str:
        self._schema.validate(env)
        if env.protocol_version != self.config.protocol_version:
            raise ProtocolError("protocol_version mismatch")
        raw = dumps_canonical(env.to_dict())
        if len(raw) > self.config.safety.max_json_chars:
            raise ProtocolError("encoded message exceeds max_json_chars")
        return raw

    def decode(self, raw: str) -> MessageEnvelope:
        data = loads_limited(
            raw,
            max_chars=self.config.safety.max_json_chars,
            max_depth=self.config.safety.max_json_depth,
            max_kv_pairs=self.config.safety.max_kv_pairs,
            max_list_items=self.config.safety.max_list_items,
        )
        if not isinstance(data, dict):
            raise ProtocolError("decoded message must be object")
        env = MessageEnvelope.from_dict(data)
        self._schema.validate(env)
        return env

    def handshake(self) -> MessageEnvelope:
        payload: dict[str, Any] = {
            "agent_name": self.config.agent_name,
            "protocol_version": self.config.protocol_version,
            "capabilities": [
                "self_description",
                "quality_assessment",
                "intent_management",
                "context_awareness",
                "self_reflection",
                "communication_protocol",
                "learning_adaptation",
            ],
        }
        env = MessageEnvelope(
            protocol_version=self.config.protocol_version,
            message_type="handshake",
            role="system",
            payload=payload,
        )
        env.validate()
        return env

    def require_payload_keys(self, env: MessageEnvelope, keys: set[str]) -> None:
        env.validate()
        missing = [k for k in keys if k not in env.payload]
        if missing:
            raise ValidationError(f"payload missing keys: {missing}")
