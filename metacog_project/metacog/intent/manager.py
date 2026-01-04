from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Iterable
import time

from ..errors import ValidationError
from .intent import Intent, IntentStatus


@dataclass(frozen=True, slots=True)
class IntentState:
    active_intent: Intent | None
    history: list[Intent]


class IntentManager:
    """A bounded intent tracker with state transitions."""

    def __init__(self, *, max_history: int = 200) -> None:
        if not isinstance(max_history, int) or max_history <= 0:
            raise ValidationError("max_history must be positive int")
        self._max_history = max_history
        self._lock = RLock()
        self._active: Intent | None = None
        self._history: list[Intent] = []

    def set_active(self, intent: Intent) -> None:
        intent.validate()
        with self._lock:
            self._active = intent
            self._history.append(intent)
            if len(self._history) > self._max_history:
                self._history = self._history[-self._max_history :]

    def update_status(self, intent_id: str, status: IntentStatus) -> None:
        if not isinstance(intent_id, str) or not intent_id:
            raise ValidationError("intent_id must be non-empty str")
        if status not in ("open", "in_progress", "blocked", "done", "canceled"):
            raise ValidationError("invalid status")
        now = int(time.time() * 1000)
        with self._lock:
            for it in reversed(self._history):
                if it.intent_id == intent_id:
                    it.status = status
                    it.updated_at_ms = now
                    it.validate()
                    if self._active and self._active.intent_id == intent_id:
                        self._active = it
                    return
        raise ValidationError("intent_id not found")

    def active(self) -> Intent | None:
        with self._lock:
            return self._active

    def history(self) -> list[Intent]:
        with self._lock:
            return list(self._history)

    def state(self) -> IntentState:
        with self._lock:
            return IntentState(active_intent=self._active, history=list(self._history))

    def tag_active(self, tags: Iterable[str]) -> None:
        with self._lock:
            if not self._active:
                return
            for t in tags:
                if not isinstance(t, str) or not t or len(t) > 64:
                    raise ValidationError("invalid tag")
                self._active.tags.add(t)
            self._active.updated_at_ms = int(time.time() * 1000)
            self._active.validate()

