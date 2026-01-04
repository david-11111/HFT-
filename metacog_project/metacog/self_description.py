from __future__ import annotations

from typing import Any

from .config import MetacogConfig
from .selfdesc.api import SelfDescriptionService


class SelfDescriber:
    def __init__(self, config: MetacogConfig) -> None:
        config.validate()
        self._config = config
        self._svc = SelfDescriptionService(config)

    def close(self) -> None:
        self._svc.close()

    def describe(self) -> dict[str, Any]:
        # Keep a stable top-level shape while enriching details.
        desc = self._svc.describe()
        desc["capabilities"] = {
            "self_description": True,
            "quality_assessment": True,
            "intent_management": True,
            "context_awareness": True,
            "self_reflection": True,
            "communication_protocol": True,
            "learning_adaptation": True,
        }
        return desc
