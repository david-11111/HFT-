from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import platform
import sys
import uuid

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class Identity:
    agent_name: str
    instance_id: str
    protocol_version: str

    def validate(self) -> None:
        if not isinstance(self.agent_name, str) or not self.agent_name:
            raise ValidationError("agent_name must be non-empty str")
        if not isinstance(self.instance_id, str) or not self.instance_id:
            raise ValidationError("instance_id must be non-empty str")
        if len(self.instance_id) > 128:
            raise ValidationError("instance_id too long")
        if not isinstance(self.protocol_version, str) or not self.protocol_version:
            raise ValidationError("protocol_version must be non-empty str")
        if len(self.protocol_version) > 64:
            raise ValidationError("protocol_version too long")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "agent_name": self.agent_name,
            "instance_id": self.instance_id,
            "protocol_version": self.protocol_version,
        }

    @staticmethod
    def new(agent_name: str, protocol_version: str) -> "Identity":
        return Identity(
            agent_name=str(agent_name),
            instance_id=str(uuid.uuid4()),
            protocol_version=str(protocol_version),
        )


@dataclass(frozen=True, slots=True)
class RuntimeFingerprint:
    python_version: str
    python_impl: str
    platform_system: str
    platform_release: str
    platform_machine: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "python_version": self.python_version,
            "python_impl": self.python_impl,
            "system": self.platform_system,
            "release": self.platform_release,
            "machine": self.platform_machine,
        }

    @staticmethod
    def detect() -> "RuntimeFingerprint":
        return RuntimeFingerprint(
            python_version=sys.version.split()[0],
            python_impl=platform.python_implementation(),
            platform_system=platform.system(),
            platform_release=platform.release(),
            platform_machine=platform.machine(),
        )

