from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from ..errors import StorageError, ValidationError


def _safe_db_path(path: str) -> Path:
    if not isinstance(path, str) or not path:
        raise ValidationError("db path must be non-empty str")
    if any(ch in path for ch in ["\x00", "\n", "\r"]):
        raise ValidationError("db path contains invalid characters")
    p = Path(path)
    if str(p).startswith("\\\\"):
        raise StorageError("UNC paths are not allowed for safety")
    return p


@dataclass(frozen=True, slots=True)
class StoreStats:
    updates: int
    reads: int


class SQLiteStore:
    """A small, safe persistence layer for learning/adaptation."""

    def __init__(self, path: str) -> None:
        self._path = _safe_db_path(path)
        self._lock = RLock()
        self._conn: sqlite3.Connection | None = None
        self._updates = 0
        self._reads = 0

    def open(self) -> None:
        with self._lock:
            if self._conn is not None:
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                str(self._path),
                timeout=3.0,
                isolation_level=None,
                check_same_thread=False,
            )
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=3000;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kv (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL,
                    updated_at_ms INTEGER NOT NULL
                );
                """
            )
            self._conn = conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> "SQLiteStore":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def stats(self) -> StoreStats:
        with self._lock:
            return StoreStats(updates=self._updates, reads=self._reads)

    def put(self, key: str, value: str, *, updated_at_ms: int) -> None:
        if not isinstance(key, str) or not key or len(key) > 256:
            raise ValidationError("key must be non-empty str with len<=256")
        if not isinstance(value, str):
            raise ValidationError("value must be str")
        if not isinstance(updated_at_ms, int) or updated_at_ms <= 0:
            raise ValidationError("updated_at_ms must be positive int")
        if len(value) > 2_000_000:
            raise ValidationError("value too large")
        with self._lock:
            if self._conn is None:
                raise StorageError("store not open")
            self._conn.execute(
                "INSERT INTO kv(k,v,updated_at_ms) VALUES(?,?,?) "
                "ON CONFLICT(k) DO UPDATE SET v=excluded.v, updated_at_ms=excluded.updated_at_ms;",
                (key, value, updated_at_ms),
            )
            self._updates += 1

    def get(self, key: str) -> str | None:
        if not isinstance(key, str) or not key or len(key) > 256:
            raise ValidationError("key must be non-empty str with len<=256")
        with self._lock:
            if self._conn is None:
                raise StorageError("store not open")
            cur = self._conn.execute("SELECT v FROM kv WHERE k=?;", (key,))
            row = cur.fetchone()
            self._reads += 1
            return None if row is None else str(row[0])

    def delete(self, key: str) -> None:
        if not isinstance(key, str) or not key or len(key) > 256:
            raise ValidationError("key must be non-empty str with len<=256")
        with self._lock:
            if self._conn is None:
                raise StorageError("store not open")
            self._conn.execute("DELETE FROM kv WHERE k=?;", (key,))
            self._updates += 1

    def dump_prefix(self, prefix: str, *, limit: int = 2000) -> dict[str, str]:
        if not isinstance(prefix, str):
            raise ValidationError("prefix must be str")
        if not isinstance(limit, int) or limit <= 0 or limit > 50_000:
            raise ValidationError("limit out of range")
        with self._lock:
            if self._conn is None:
                raise StorageError("store not open")
            cur = self._conn.execute(
                "SELECT k,v FROM kv WHERE k LIKE ? ORDER BY k LIMIT ?;",
                (prefix + "%", limit),
            )
            out: dict[str, str] = {}
            for k, v in cur.fetchall():
                out[str(k)] = str(v)
            self._reads += 1
            return out

