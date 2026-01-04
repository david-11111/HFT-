from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time
import uuid

from ..errors import StorageError, ValidationError
from ..storage.sqlite_store import SQLiteStore
from ..util.safe_json import dumps_canonical, loads_limited


@dataclass(frozen=True, slots=True)
class EvolveTask:
    task_id: str
    created_at_ms: int
    prompt: str
    tags: list[str]
    source: str  # queue|auto|user|remote

    def validate(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id:
            raise ValidationError("task_id must be non-empty str")
        if not isinstance(self.created_at_ms, int) or self.created_at_ms <= 0:
            raise ValidationError("created_at_ms must be positive int")
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValidationError("prompt must be non-empty str")
        if len(self.prompt) > 20_000:
            raise ValidationError("prompt too long")
        if not isinstance(self.tags, list) or not all(isinstance(t, str) for t in self.tags):
            raise ValidationError("tags must be list[str]")
        if len(self.tags) > 32:
            raise ValidationError("too many tags")
        if not isinstance(self.source, str) or self.source not in ("queue", "auto", "user", "remote"):
            raise ValidationError("source must be queue|auto|user|remote")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "task_id": self.task_id,
            "created_at_ms": self.created_at_ms,
            "prompt": self.prompt,
            "tags": self.tags[:32],
            "source": self.source,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "EvolveTask":
        if not isinstance(d, dict):
            raise ValidationError("task must be dict")
        task = EvolveTask(
            task_id=str(d.get("task_id", "")),
            created_at_ms=int(d.get("created_at_ms", 0) or 0),
            prompt=str(d.get("prompt", "")),
            tags=[t for t in (d.get("tags", []) or []) if isinstance(t, str)][:32],
            source=str(d.get("source", "queue")),
        )
        task.validate()
        return task


class TaskQueue:
    """A bounded persistent task queue using the SQLiteStore KV backend.

    This is intentionally simple (single process) and uses a single KV key.
    """

    _KEY = "evolution.task_queue.v1"

    def __init__(self, store: SQLiteStore) -> None:
        if not isinstance(store, SQLiteStore):
            raise ValidationError("store must be SQLiteStore")
        self._store = store

    def size(self) -> int:
        data = self._load()
        return len(data["tasks"])

    def enqueue(self, prompt: str, *, tags: list[str] | None = None, source: str = "user") -> EvolveTask:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValidationError("prompt must be non-empty str")
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValidationError("tags must be list[str]")
        if source not in ("queue", "auto", "user", "remote"):
            raise ValidationError("invalid source")

        task = EvolveTask(
            task_id=str(uuid.uuid4()),
            created_at_ms=int(time.time() * 1000),
            prompt=prompt.strip(),
            tags=[t.strip()[:64] for t in tags if t.strip()][:32],
            source=source,
        )
        task.validate()

        data = self._load()
        tasks: list[dict[str, Any]] = data["tasks"]
        tasks.append(task.to_dict())
        # Keep newest N tasks (drop oldest).
        max_tasks = int(data.get("max_tasks", 500))
        if max_tasks <= 0 or max_tasks > 5000:
            max_tasks = 500
        if len(tasks) > max_tasks:
            tasks[:] = tasks[-max_tasks:]
        self._save(tasks=tasks, max_tasks=max_tasks)
        return task

    def dequeue(self) -> EvolveTask | None:
        data = self._load()
        tasks: list[dict[str, Any]] = data["tasks"]
        if not tasks:
            return None
        item = tasks.pop(0)
        self._save(tasks=tasks, max_tasks=int(data.get("max_tasks", 500)))
        return EvolveTask.from_dict(item)

    def peek(self, *, limit: int = 20) -> list[EvolveTask]:
        if not isinstance(limit, int) or limit <= 0 or limit > 200:
            raise ValidationError("limit out of range")
        data = self._load()
        tasks: list[dict[str, Any]] = data["tasks"]
        out: list[EvolveTask] = []
        for item in tasks[:limit]:
            try:
                out.append(EvolveTask.from_dict(item))
            except Exception:
                continue
        return out

    def clear(self) -> None:
        self._save(tasks=[], max_tasks=500)

    def _load(self) -> dict[str, Any]:
        try:
            self._store.open()
            raw = self._store.get(self._KEY)
        except Exception as e:
            raise StorageError(f"task queue read failed: {type(e).__name__}") from e

        if not raw:
            return {"version": 1, "tasks": [], "max_tasks": 500}
        try:
            data = loads_limited(raw, max_chars=400_000, max_depth=30, max_kv_pairs=20_000, max_list_items=30_000)
        except Exception:
            return {"version": 1, "tasks": [], "max_tasks": 500}
        if not isinstance(data, dict):
            return {"version": 1, "tasks": [], "max_tasks": 500}
        tasks = data.get("tasks", [])
        if not isinstance(tasks, list):
            tasks = []
        max_tasks = data.get("max_tasks", 500)
        if not isinstance(max_tasks, int):
            max_tasks = 500
        # Light sanitize: ensure each task is dict.
        tasks2 = [t for t in tasks if isinstance(t, dict)]
        return {"version": 1, "tasks": tasks2, "max_tasks": max_tasks}

    def _save(self, *, tasks: list[dict[str, Any]], max_tasks: int) -> None:
        if not isinstance(tasks, list) or not all(isinstance(t, dict) for t in tasks):
            raise ValidationError("tasks must be list[dict]")
        if not isinstance(max_tasks, int) or max_tasks <= 0 or max_tasks > 5000:
            raise ValidationError("max_tasks out of range")
        payload = dumps_canonical({"version": 1, "tasks": tasks, "max_tasks": max_tasks})
        if len(payload) > 400_000:
            # Prevent storage ballooning.
            tasks = tasks[-min(len(tasks), 100) :]
            payload = dumps_canonical({"version": 1, "tasks": tasks, "max_tasks": max_tasks})
        now = int(time.time() * 1000)
        self._store.open()
        self._store.put(self._KEY, payload, updated_at_ms=now)
