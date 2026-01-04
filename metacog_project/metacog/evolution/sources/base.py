from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from ...errors import ValidationError


@dataclass(frozen=True, slots=True)
class SourceFetchResult:
    ok: bool
    fetched: int
    accepted: int
    rejected: int
    notes: str
    tasks: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "fetched": int(self.fetched),
            "accepted": int(self.accepted),
            "rejected": int(self.rejected),
            "notes": str(self.notes)[:500],
            "tasks": list(self.tasks)[:200],
        }


class TaskSource(Protocol):
    name: str

    def fetch_tasks(self) -> SourceFetchResult:
        """Return a bounded list of tasks as dicts:

        Required keys:
        - prompt: str

        Optional:
        - tags: list[str]
        """


def validate_task_dict(d: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(d, dict):
        return False, "not_dict"
    prompt = d.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return False, "missing_prompt"
    if len(prompt) > 20_000:
        return False, "prompt_too_long"
    tags = d.get("tags", [])
    if tags is None:
        tags = []
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        return False, "bad_tags"
    if len(tags) > 32:
        return False, "too_many_tags"
    return True, "ok"


def require_non_empty_str(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be non-empty str")
    return value.strip()

