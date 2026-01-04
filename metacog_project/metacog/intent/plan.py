from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Iterable
import time
import uuid
from threading import RLock

from ..errors import ValidationError


TaskStatus = Literal["todo", "doing", "blocked", "done", "canceled"]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _require_non_empty_str(name: str, value: str, *, max_len: int = 2000) -> str:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{name} must be non-empty str")
    if len(value) > max_len:
        raise ValidationError(f"{name} too long")
    return value


@dataclass(slots=True)
class Task:
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = ""
    status: TaskStatus = "todo"
    details: str = ""
    tags: set[str] = field(default_factory=set)
    depends_on: set[str] = field(default_factory=set)
    created_at_ms: int = field(default_factory=_now_ms)
    updated_at_ms: int = field(default_factory=_now_ms)

    def validate(self) -> None:
        _require_non_empty_str("task_id", self.task_id, max_len=128)
        _require_non_empty_str("title", self.title, max_len=400)
        if self.status not in ("todo", "doing", "blocked", "done", "canceled"):
            raise ValidationError("invalid task status")
        if not isinstance(self.details, str):
            raise ValidationError("details must be str")
        if len(self.details) > 20_000:
            raise ValidationError("details too long")
        if not isinstance(self.tags, set) or any((not isinstance(t, str) or not t) for t in self.tags):
            raise ValidationError("tags must be set[str]")
        if not isinstance(self.depends_on, set) or any(
            (not isinstance(d, str) or not d) for d in self.depends_on
        ):
            raise ValidationError("depends_on must be set[str]")
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")
        if not isinstance(self.updated_at_ms, int) or self.updated_at_ms <= 0:
            raise ValidationError("updated_at_ms must be positive int")


@dataclass(frozen=True, slots=True)
class PlanSnapshot:
    intent_id: str
    tasks: list[Task]


class PlanManager:
    """A small task planner for '意图管理' that remains bounded and auditable."""

    def __init__(self, *, max_tasks: int = 200) -> None:
        if not isinstance(max_tasks, int) or max_tasks <= 0 or max_tasks > 5000:
            raise ValidationError("max_tasks out of range")
        self._max_tasks = max_tasks
        self._lock = RLock()
        self._intent_id: str = ""
        self._tasks: dict[str, Task] = {}

    def reset(self, *, intent_id: str) -> None:
        _require_non_empty_str("intent_id", intent_id, max_len=128)
        with self._lock:
            self._intent_id = intent_id
            self._tasks.clear()

    def add_task(
        self,
        *,
        title: str,
        details: str = "",
        tags: Iterable[str] = (),
        depends_on: Iterable[str] = (),
    ) -> Task:
        _require_non_empty_str("title", title, max_len=400)
        if not isinstance(details, str):
            raise ValidationError("details must be str")
        now = _now_ms()
        task = Task(title=title, details=details, created_at_ms=now, updated_at_ms=now)
        for t in tags:
            if not isinstance(t, str) or not t or len(t) > 64:
                raise ValidationError("invalid tag")
            task.tags.add(t)
        for d in depends_on:
            if not isinstance(d, str) or not d:
                raise ValidationError("invalid dependency id")
            task.depends_on.add(d)
        task.validate()

        with self._lock:
            if len(self._tasks) >= self._max_tasks:
                # bounded: evict oldest 'done/canceled' first
                done = [x for x in self._tasks.values() if x.status in ("done", "canceled")]
                done.sort(key=lambda x: x.updated_at_ms)
                if done:
                    self._tasks.pop(done[0].task_id, None)
                else:
                    raise ValidationError("task budget exceeded")
            self._tasks[task.task_id] = task
        return task

    def set_status(self, task_id: str, status: TaskStatus) -> None:
        _require_non_empty_str("task_id", task_id, max_len=128)
        if status not in ("todo", "doing", "blocked", "done", "canceled"):
            raise ValidationError("invalid task status")
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise ValidationError("task_id not found")
            if status == "doing":
                # single-task 'doing' guard
                for t in self._tasks.values():
                    if t.status == "doing" and t.task_id != task_id:
                        t.status = "todo"
                        t.updated_at_ms = _now_ms()
            task.status = status
            task.updated_at_ms = _now_ms()
            task.validate()

    def validate_dependencies(self) -> None:
        with self._lock:
            for t in self._tasks.values():
                for dep in t.depends_on:
                    if dep not in self._tasks:
                        raise ValidationError(f"missing dependency: {dep}")
                    if dep == t.task_id:
                        raise ValidationError("task cannot depend on itself")

    def snapshot(self) -> PlanSnapshot:
        with self._lock:
            tasks = list(self._tasks.values())
            tasks.sort(key=lambda x: x.created_at_ms)
            return PlanSnapshot(intent_id=self._intent_id, tasks=[t for t in tasks])

    def export(self) -> dict:
        snap = self.snapshot()
        return {
            "intent_id": snap.intent_id,
            "tasks": [
                {
                    "id": t.task_id,
                    "title": t.title,
                    "status": t.status,
                    "tags": sorted(t.tags),
                    "depends_on": sorted(t.depends_on),
                    "updated_at_ms": t.updated_at_ms,
                }
                for t in snap.tasks
            ],
        }

    def propose_default_plan(self, *, intent_text: str) -> dict:
        """Create a simple default plan from intent text (deterministic heuristics)."""
        _require_non_empty_str("intent_text", intent_text, max_len=50_000)
        with self._lock:
            self._tasks.clear()

        # This plan matches the common "write high-quality code" workflow.
        t1 = self.add_task(title="Clarify requirements & constraints", tags=["intent"])
        t2 = self.add_task(title="Design module boundaries & APIs", tags=["design"], depends_on=[t1.task_id])
        t3 = self.add_task(title="Implement core logic with safety checks", tags=["impl"], depends_on=[t2.task_id])
        t4 = self.add_task(title="Add tests (unit + edge cases)", tags=["test"], depends_on=[t3.task_id])
        t5 = self.add_task(title="Run tests and validate budgets", tags=["verify"], depends_on=[t4.task_id])
        self.set_status(t1.task_id, "doing")
        return self.export()

