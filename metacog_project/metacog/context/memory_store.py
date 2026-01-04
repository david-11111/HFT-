from __future__ import annotations

from dataclasses import dataclass
from collections import OrderedDict
import time
from threading import RLock
from typing import Any

from ..errors import BudgetExceededError, ValidationError
from ..util.limits import SizeBudget


@dataclass(frozen=True, slots=True)
class MemoryItem:
    key: str
    value: str
    created_at_ms: int
    updated_at_ms: int
    expires_at_ms: int | None
    hits: int


class WorkingMemory:
    """A bounded, thread-safe key/value memory with TTL and LRU eviction.

    Goals:
    - Prevent unbounded growth (hard budgets).
    - Avoid memory leaks by keeping bounded internal structures.
    - Support safe export for context inclusion.
    """

    def __init__(self, *, budget: SizeBudget, default_ttl_s: float | None = 3600.0) -> None:
        budget.validate()
        if default_ttl_s is not None:
            if not isinstance(default_ttl_s, (float, int)) or float(default_ttl_s) <= 0:
                raise ValidationError("default_ttl_s must be positive float or None")
        self._budget = budget
        self._default_ttl_s = float(default_ttl_s) if default_ttl_s is not None else None
        self._lock = RLock()
        self._items: "OrderedDict[str, MemoryItem]" = OrderedDict()

    def _now_ms(self) -> int:
        return int(time.time() * 1000)

    def _calc_chars(self) -> int:
        return sum(len(k) + len(it.value) for k, it in self._items.items())

    def _purge_expired_locked(self) -> None:
        now = self._now_ms()
        dead = [k for k, it in self._items.items() if it.expires_at_ms is not None and it.expires_at_ms <= now]
        for k in dead:
            self._items.pop(k, None)

    def _evict_locked(self) -> None:
        while len(self._items) > self._budget.max_items or self._calc_chars() > self._budget.max_chars:
            # Pop least-recently-used
            if not self._items:
                break
            self._items.popitem(last=False)

    def put(self, key: str, value: str, *, ttl_s: float | None = None) -> None:
        if not isinstance(key, str) or not key or len(key) > 128:
            raise ValidationError("key must be non-empty str len<=128")
        if not isinstance(value, str):
            raise ValidationError("value must be str")
        if len(value) > 200_000:
            raise BudgetExceededError("value too large for memory")
        if ttl_s is None:
            ttl_s = self._default_ttl_s
        if ttl_s is not None and (not isinstance(ttl_s, (float, int)) or float(ttl_s) <= 0):
            raise ValidationError("ttl_s must be positive float or None")

        now = self._now_ms()
        expires = None if ttl_s is None else now + int(float(ttl_s) * 1000)
        with self._lock:
            self._purge_expired_locked()
            it = self._items.get(key)
            if it is None:
                it = MemoryItem(
                    key=key,
                    value=value,
                    created_at_ms=now,
                    updated_at_ms=now,
                    expires_at_ms=expires,
                    hits=0,
                )
            else:
                it = MemoryItem(
                    key=key,
                    value=value,
                    created_at_ms=it.created_at_ms,
                    updated_at_ms=now,
                    expires_at_ms=expires,
                    hits=it.hits,
                )
                self._items.pop(key, None)
            self._items[key] = it
            self._evict_locked()

    def get(self, key: str) -> str | None:
        if not isinstance(key, str) or not key:
            raise ValidationError("key must be non-empty str")
        with self._lock:
            self._purge_expired_locked()
            it = self._items.get(key)
            if it is None:
                return None
            # Update LRU order + hits.
            self._items.pop(key, None)
            it2 = MemoryItem(
                key=it.key,
                value=it.value,
                created_at_ms=it.created_at_ms,
                updated_at_ms=self._now_ms(),
                expires_at_ms=it.expires_at_ms,
                hits=it.hits + 1,
            )
            self._items[key] = it2
            return it2.value

    def delete(self, key: str) -> None:
        if not isinstance(key, str) or not key:
            raise ValidationError("key must be non-empty str")
        with self._lock:
            self._items.pop(key, None)

    def search(self, query: str, *, limit: int = 20) -> list[MemoryItem]:
        if not isinstance(query, str) or not query:
            raise ValidationError("query must be non-empty str")
        if not isinstance(limit, int) or limit <= 0 or limit > 1000:
            raise ValidationError("limit out of range")
        with self._lock:
            self._purge_expired_locked()
            out: list[MemoryItem] = []
            for it in reversed(self._items.values()):
                if query in it.key or query in it.value:
                    out.append(it)
                    if len(out) >= limit:
                        break
            return out

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._purge_expired_locked()
            items = list(self._items.values())
            return {
                "count": len(items),
                "chars": self._calc_chars(),
                "budget": {"max_items": self._budget.max_items, "max_chars": self._budget.max_chars},
                "items": [
                    {
                        "key": it.key,
                        "value": it.value,
                        "updated_at_ms": it.updated_at_ms,
                        "expires_at_ms": it.expires_at_ms,
                        "hits": it.hits,
                    }
                    for it in items[-min(len(items), 100) :]
                ],
            }

