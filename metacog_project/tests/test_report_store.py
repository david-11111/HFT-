from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from metacog.errors import StorageError, ValidationError
from metacog.evolution.report_store import ReportStore, _safe_rel_dir
from metacog.storage.sqlite_store import SQLiteStore


class TestReportStore(unittest.TestCase):
    def test_safe_rel_dir_rejects_absolute(self) -> None:
        with self.assertRaises(ValidationError):
            _safe_rel_dir("")
        with self.assertRaises(ValidationError):
            _safe_rel_dir("x\ny")
        with self.assertRaises(ValidationError):
            _safe_rel_dir("\\\\server\\share")
        with self.assertRaises(ValidationError):
            _safe_rel_dir("C:\\abs")

    def test_save_writes_file_and_get_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                rs = ReportStore(store, directory="reports")
                r = rs.save({"hello": "world"}, write_file=True)
                self.assertTrue(r.report_id)
                fp = os.path.join(os.getcwd(), "reports", f"{r.report_id}.json")
                self.assertTrue(os.path.exists(fp))
                got = rs.get(r.report_id)
                self.assertIsInstance(got, dict)
                self.assertEqual(got.get("hello"), "world")
                self.assertEqual(got.get("report_id"), r.report_id)

    def test_list_recent_handles_bad_index(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                store.put("evolution.report.index.v1", "not json", updated_at_ms=1)
                rs = ReportStore(store, directory="reports")
                rows = rs.list_recent(limit=10)
                self.assertEqual(rows, [])

    def test_save_raises_storage_error_on_put_failure(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            with SQLiteStore(db) as store:
                rs = ReportStore(store, directory="reports")
                with mock.patch.object(store, "put", side_effect=RuntimeError("x")):
                    with self.assertRaises(StorageError):
                        rs.save({"a": 1}, write_file=False)


if __name__ == "__main__":
    unittest.main()

