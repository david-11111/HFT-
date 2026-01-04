from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import difflib
import time

from ..errors import ValidationError
from ..util.text import normalize_whitespace, truncate_end
from .intent import Intent


@dataclass(frozen=True, slots=True)
class IntentDelta:
    ts_ms: int
    from_summary: str
    to_summary: str
    similarity: float
    changed: bool
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "from_summary": self.from_summary,
            "to_summary": self.to_summary,
            "similarity": self.similarity,
            "changed": self.changed,
            "notes": self.notes,
        }


class IntentEvolutionTracker:
    """Track intent changes over time (evolution)."""

    def __init__(self, *, change_threshold: float = 0.78, max_history: int = 200) -> None:
        if not isinstance(change_threshold, (float, int)):
            raise ValidationError("change_threshold must be float")
        self._th = float(change_threshold)
        if self._th <= 0 or self._th >= 1.0:
            raise ValidationError("change_threshold must be in (0,1)")
        if not isinstance(max_history, int) or max_history <= 0:
            raise ValidationError("max_history must be positive int")
        self._max = max_history
        self._deltas: list[IntentDelta] = []
        self._last: Intent | None = None

    def update(self, intent: Intent) -> IntentDelta:
        intent.validate()
        now = int(time.time() * 1000)
        if self._last is None:
            d = IntentDelta(
                ts_ms=now,
                from_summary="",
                to_summary=truncate_end(intent.summary, max_chars=200),
                similarity=1.0,
                changed=False,
                notes="initial",
            )
            self._last = intent
            self._push(d)
            return d

        a = normalize_whitespace(self._last.summary, preserve_newlines=False)
        b = normalize_whitespace(intent.summary, preserve_newlines=False)
        sim = difflib.SequenceMatcher(a=a[:4000], b=b[:4000]).ratio()
        changed = sim < self._th or self._last.intent_type != intent.intent_type
        notes = "type_change" if self._last.intent_type != intent.intent_type else ("changed" if changed else "stable")

        d = IntentDelta(
            ts_ms=now,
            from_summary=truncate_end(self._last.summary, max_chars=200),
            to_summary=truncate_end(intent.summary, max_chars=200),
            similarity=float(sim),
            changed=bool(changed),
            notes=notes,
        )
        self._last = intent
        self._push(d)
        return d

    def history(self) -> list[IntentDelta]:
        return list(self._deltas)

    def _push(self, d: IntentDelta) -> None:
        self._deltas.append(d)
        if len(self._deltas) > self._max:
            self._deltas = self._deltas[-self._max :]

