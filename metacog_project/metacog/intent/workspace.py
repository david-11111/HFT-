from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any
import time

from ..errors import ValidationError
from ..util.limits import SizeBudget
from ..util.text import truncate_end
from .extractor import IntentExtractor, IntentCandidate
from .ranker import IntentRanker, RankedIntent


@dataclass(frozen=True, slots=True)
class IntentWorkspaceState:
    ts_ms: int
    active: dict[str, Any] | None
    queue: list[dict[str, Any]]
    history: list[dict[str, Any]]


class IntentWorkspace:
    """Manage multiple intents: extraction -> ranking -> active selection -> history.

    This is a bounded, thread-safe structure to prevent unbounded growth.
    """

    def __init__(self, *, max_text_chars: int, max_lines: int, budget: SizeBudget | None = None) -> None:
        self._extractor = IntentExtractor(max_text_chars=max_text_chars, max_lines=max_lines)
        self._ranker = IntentRanker()
        self._budget = budget or SizeBudget(max_items=200, max_chars=80_000)
        self._budget.validate()
        self._lock = RLock()
        self._active: RankedIntent | None = None
        self._queue: list[RankedIntent] = []
        self._history: list[RankedIntent] = []

    def ingest(self, text: str) -> RankedIntent:
        """Extract and rank intents from text; sets the highest priority as active."""
        candidates = self._extractor.extract(text)
        ranked = self._ranker.rank(candidates)
        if not ranked:
            raise ValidationError("no ranked intents")
        with self._lock:
            self._active = ranked[0]
            self._queue = ranked[1:10]
            self._history.append(ranked[0])
            self._enforce_budget_locked()
            return ranked[0]

    def active(self) -> RankedIntent | None:
        with self._lock:
            return self._active

    def queue(self) -> list[RankedIntent]:
        with self._lock:
            return list(self._queue)

    def history(self) -> list[RankedIntent]:
        with self._lock:
            return list(self._history)

    def pop_next(self) -> RankedIntent | None:
        with self._lock:
            if not self._queue:
                return None
            nxt = self._queue.pop(0)
            self._active = nxt
            self._history.append(nxt)
            self._enforce_budget_locked()
            return nxt

    def clear(self) -> None:
        with self._lock:
            self._active = None
            self._queue.clear()
            self._history.clear()

    def snapshot(self) -> IntentWorkspaceState:
        with self._lock:
            return IntentWorkspaceState(
                ts_ms=int(time.time() * 1000),
                active=self._active.to_dict() if self._active else None,
                queue=[r.to_dict() for r in self._queue],
                history=[r.to_dict() for r in self._history[-50:]],
            )

    def _enforce_budget_locked(self) -> None:
        # Item count budget.
        if len(self._history) > self._budget.max_items:
            self._history = self._history[-self._budget.max_items :]
        # Char budget: approximate using summaries only.
        while self._approx_chars_locked() > self._budget.max_chars and self._history:
            self._history.pop(0)

    def _approx_chars_locked(self) -> int:
        total = 0
        if self._active:
            total += len(self._active.candidate.summary)
        for r in self._queue:
            total += len(r.candidate.summary)
        for r in self._history:
            total += len(r.candidate.summary)
        return total


def candidates_to_text(candidates: list[IntentCandidate]) -> str:
    if not isinstance(candidates, list):
        raise ValidationError("candidates must be list")
    parts: list[str] = []
    for c in candidates[:20]:
        if isinstance(c, IntentCandidate):
            parts.append("- " + truncate_end(c.summary, max_chars=160))
    return "\n".join(parts)

