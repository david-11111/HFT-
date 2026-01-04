from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any, Iterable

from ..config import ContextBudgets
from ..errors import BudgetExceededError
from ..protocol.messages import MessageEnvelope
from ..util.limits import require_text_within_limits
from .summarizer import ExtractiveSummarizer


@dataclass(slots=True)
class ContextSnapshot:
    total_messages: int
    total_chars: int
    summarized: bool
    summary: str
    messages: list[MessageEnvelope]


class ContextManager:
    """Bounded conversation/context manager with overflow prevention."""

    def __init__(self, budgets: ContextBudgets) -> None:
        budgets.validate()
        self._budgets = budgets
        self._lock = RLock()
        self._messages: list[MessageEnvelope] = []
        self._summarizer = ExtractiveSummarizer()
        self._summary: str = ""
        self._summarized: bool = False

    def _message_text(self, env: MessageEnvelope) -> str:
        text = env.payload.get("text")
        return text if isinstance(text, str) else ""

    def _total_chars(self, messages: Iterable[MessageEnvelope]) -> int:
        return sum(len(self._message_text(m)) for m in messages) + len(self._summary)

    def add(self, env: MessageEnvelope) -> None:
        env.validate()
        text = self._message_text(env)
        require_text_within_limits(
            text,
            max_chars=self._budgets.max_chars_per_message,
            max_lines=250_000,
            field="message.payload.text",
        )
        with self._lock:
            if len(self._messages) >= self._budgets.max_messages:
                self._summarize_locked()
                if len(self._messages) >= self._budgets.max_messages:
                    self._messages.pop(0)
            self._messages.append(env)
            self._enforce_budget_locked()

    def _summarize_locked(self) -> None:
        if not self._messages:
            return
        cut = max(1, len(self._messages) // 2)
        chunk = self._messages[:cut]
        remaining = self._messages[cut:]
        joined = "\n".join(
            f"[{m.role}/{m.message_type}] {self._message_text(m)}".strip() for m in chunk
        ).strip()
        if joined:
            merged = (self._summary + "\n" + joined).strip() if self._summary else joined
            self._summary = self._summarizer.summarize(
                merged, target_chars=self._budgets.summary_target_chars
            )
            self._summarized = True
        self._messages = remaining

    def _enforce_budget_locked(self) -> None:
        while self._total_chars(self._messages) > self._budgets.max_chars_total:
            if self._messages:
                self._summarize_locked()
            else:
                if len(self._summary) > self._budgets.max_chars_total:
                    self._summary = self._summary[: self._budgets.max_chars_total]
                    return
                raise BudgetExceededError("context budget exceeded and cannot be reduced")

    def snapshot(self) -> ContextSnapshot:
        with self._lock:
            msgs = list(self._messages)
            total_chars = self._total_chars(msgs)
            return ContextSnapshot(
                total_messages=len(msgs),
                total_chars=total_chars,
                summarized=self._summarized,
                summary=self._summary,
                messages=msgs,
            )

    def export_for_model(self) -> dict[str, Any]:
        snap = self.snapshot()
        return {
            "summary": snap.summary,
            "messages": [
                {
                    "role": m.role,
                    "type": m.message_type,
                    "text": self._message_text(m),
                    "created_at_ms": m.created_at_ms,
                }
                for m in snap.messages
            ],
            "budgets": {
                "max_messages": self._budgets.max_messages,
                "max_chars_total": self._budgets.max_chars_total,
            },
            "stats": {
                "total_messages": snap.total_messages,
                "total_chars": snap.total_chars,
                "summarized": snap.summarized,
            },
        }

    def clear(self) -> None:
        with self._lock:
            self._messages.clear()
            self._summary = ""
            self._summarized = False

