from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import time
import uuid

from ..errors import StorageError, ValidationError
from ..storage.sqlite_store import SQLiteStore
from ..util.safe_json import dumps_canonical, loads_limited


def _safe_rel_dir(path: str) -> Path:
    if not isinstance(path, str) or not path:
        raise ValidationError("path must be non-empty str")
    if any(ch in path for ch in ["\x00", "\n", "\r"]):
        raise ValidationError("path contains invalid characters")
    p = Path(path)
    if p.is_absolute() or str(p).startswith("\\\\"):
        raise ValidationError("absolute/UNC paths are not allowed")
    return p


@dataclass(frozen=True, slots=True)
class StoredReport:
    report_id: str
    ts_ms: int
    key: str
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {"report_id": self.report_id, "ts_ms": self.ts_ms, "key": self.key, "sha256": self.sha256}


class ReportStore:
    """Persist bounded experiment reports to SQLiteStore and optionally to JSON files."""

    _PREFIX = "evolution.report."
    _INDEX = "evolution.report.index.v1"

    def __init__(self, store: SQLiteStore | None, *, directory: str = "metacog_reports") -> None:
        self._store = store
        self._dir = _safe_rel_dir(directory)

    def save(self, report: dict[str, Any], *, write_file: bool = True) -> StoredReport:
        if not isinstance(report, dict):
            raise ValidationError("report must be dict")
        ts = int(time.time() * 1000)
        report_id = f"{ts:x}-{uuid.uuid4().hex[:16]}"
        # Persist report_id inside the report payload to make the loop auditable from the artifact alone.
        report2 = dict(report)
        report2["report_id"] = report_id
        raw = dumps_canonical(report2)
        if len(raw) > 1_500_000:
            raise ValidationError("report too large")
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        key = self._PREFIX + report_id

        if self._store:
            try:
                self._store.open()
                self._store.put(key, raw, updated_at_ms=ts)
                self._update_index(StoredReport(report_id=report_id, ts_ms=ts, key=key, sha256=sha))
            except Exception as e:
                raise StorageError(f"report store failed: {type(e).__name__}") from e

        if write_file:
            out_dir = Path.cwd() / self._dir
            out_dir.mkdir(parents=True, exist_ok=True)
            fp = out_dir / f"{report_id}.json"
            fp.write_text(raw, encoding="utf-8")

        return StoredReport(report_id=report_id, ts_ms=ts, key=key, sha256=sha)

    def get(self, report_id: str) -> dict[str, Any] | None:
        if not isinstance(report_id, str) or not report_id:
            raise ValidationError("report_id must be non-empty str")
        if not self._store:
            return None
        key = self._PREFIX + report_id
        self._store.open()
        raw = self._store.get(key)
        if not raw:
            return None
        try:
            data = loads_limited(raw, max_chars=1_600_000, max_depth=50, max_kv_pairs=200_000, max_list_items=200_000)
        except Exception:
            return None
        return data if isinstance(data, dict) else None

    def list_recent(self, *, limit: int = 20) -> list[StoredReport]:
        if not isinstance(limit, int) or limit <= 0 or limit > 200:
            raise ValidationError("limit out of range")
        if not self._store:
            return []
        self._store.open()
        raw = self._store.get(self._INDEX)
        if not raw:
            return []
        try:
            data = loads_limited(raw, max_chars=500_000, max_depth=20, max_kv_pairs=50_000, max_list_items=50_000)
        except Exception:
            return []
        if not isinstance(data, dict):
            return []
        rows = data.get("rows", [])
        if not isinstance(rows, list):
            return []
        out: list[StoredReport] = []
        for r in rows[-limit:]:
            if isinstance(r, dict):
                rid = str(r.get("report_id", ""))
                key = str(r.get("key", ""))
                sha = str(r.get("sha256", ""))
                ts = int(r.get("ts_ms", 0) or 0)
                if rid and key and sha and ts > 0:
                    out.append(StoredReport(report_id=rid, ts_ms=ts, key=key, sha256=sha))
        return out[::-1]

    def _update_index(self, row: StoredReport) -> None:
        if not self._store:
            return
        self._store.open()
        raw = self._store.get(self._INDEX)
        rows: list[dict[str, Any]] = []
        if raw:
            try:
                data = loads_limited(raw, max_chars=500_000, max_depth=20, max_kv_pairs=50_000, max_list_items=50_000)
                if isinstance(data, dict) and isinstance(data.get("rows", []), list):
                    rows = [x for x in data["rows"] if isinstance(x, dict)]
            except Exception:
                rows = []
        rows.append(row.to_dict())
        rows = rows[-200:]
        payload = dumps_canonical({"version": 1, "rows": rows})
        self._store.put(self._INDEX, payload, updated_at_ms=int(time.time() * 1000))
