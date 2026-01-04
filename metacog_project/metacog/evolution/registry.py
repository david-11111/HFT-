from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import json
import time
from threading import RLock

from ..config import MetacogConfig
from ..errors import StorageError, ValidationError
from ..storage.sqlite_store import SQLiteStore
from ..util.safe_json import dumps_canonical
from .policies import StrategyBundle


@dataclass(frozen=True, slots=True)
class PolicySnapshot:
    ts_ms: int
    active: StrategyBundle
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {"ts_ms": self.ts_ms, "active": self.active.to_dict(), "notes": self.notes}


class PolicyRegistry:
    """Persist and retrieve the active strategy bundle safely (bounded, auditable)."""

    _KEY = "evolution.policy.active.v1"

    def __init__(self, config: MetacogConfig, store: SQLiteStore | None) -> None:
        config.validate()
        self._cfg = config
        self._store = store if (store and config.storage.enabled) else None
        self._lock = RLock()
        self._active = StrategyBundle()
        self._notes = "default"
        self._load()

    def active(self) -> PolicySnapshot:
        with self._lock:
            return PolicySnapshot(ts_ms=int(time.time() * 1000), active=self._active, notes=self._notes)

    def set_active(self, bundle: StrategyBundle, *, notes: str = "") -> PolicySnapshot:
        bundle.validate()
        if not isinstance(notes, str):
            raise ValidationError("notes must be str")
        if len(notes) > 2000:
            raise ValidationError("notes too long")
        with self._lock:
            self._active = bundle
            self._notes = notes
            self._persist()
            return self.active()

    def _load(self) -> None:
        if not self._store:
            return
        try:
            self._store.open()
            raw = self._store.get(self._KEY)
            if not raw:
                return
            data = json.loads(raw)
            if not isinstance(data, dict):
                return
            bundle = StrategyBundle.from_dict(data.get("bundle", {}))
            notes = str(data.get("notes", ""))
            with self._lock:
                self._active = bundle
                self._notes = notes[:2000]
        except Exception:
            return

    def _persist(self) -> None:
        if not self._store:
            return
        payload = dumps_canonical({"bundle": self._active.to_dict(), "notes": self._notes})
        if len(payload) > 200_000:
            raise ValidationError("policy payload too large")
        now = int(time.time() * 1000)
        self._store.put(self._KEY, payload, updated_at_ms=now)

