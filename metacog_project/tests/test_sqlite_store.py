from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from metacog.errors import StorageError, ValidationError
from metacog.storage.sqlite_store import SQLiteStore, _safe_db_path


class TestSafeDbPath(unittest.TestCase):
    def test_validation(self) -> None:
        with self.assertRaises(ValidationError):
            _safe_db_path("")
        with self.assertRaises(ValidationError):
            _safe_db_path("a\nb")
        with self.assertRaises(StorageError):
            _safe_db_path(r"\\server\share\db.sqlite3")


class TestSQLiteStore(unittest.TestCase):
    def test_open_close_and_context_manager(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            import sqlite3

            real_connect = sqlite3.connect
            with patch("metacog.storage.sqlite_store.sqlite3.connect") as connect:
                connect.side_effect = real_connect
                store = SQLiteStore(path)
                store.open()
                connect.assert_called()
                store.close()

            with SQLiteStore(path) as store2:
                store2.put("k", "v", updated_at_ms=1)
                self.assertEqual(store2.get("k"), "v")

    def test_put_get_delete_and_stats(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            with SQLiteStore(path) as store:
                store.put("k1", "v1", updated_at_ms=1)
                store.put("k2", "v2", updated_at_ms=2)
                self.assertEqual(store.get("k1"), "v1")
                store.delete("k1")
                self.assertIsNone(store.get("k1"))
                st = store.stats()
                self.assertGreaterEqual(st.updates, 3)
                self.assertGreaterEqual(st.reads, 2)

    def test_requires_open(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            store = SQLiteStore(path)
            with self.assertRaises(StorageError):
                store.get("k")
            with self.assertRaises(StorageError):
                store.put("k", "v", updated_at_ms=1)

    def test_validation_errors(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            with SQLiteStore(path) as store:
                with self.assertRaises(ValidationError):
                    store.put("", "v", updated_at_ms=1)
                with self.assertRaises(ValidationError):
                    store.put("k", 1, updated_at_ms=1)  # type: ignore[arg-type]
                with self.assertRaises(ValidationError):
                    store.put("k", "v", updated_at_ms=0)
                with self.assertRaises(ValidationError):
                    store.get("")
                with self.assertRaises(ValidationError):
                    store.delete("")

    def test_dump_prefix_and_limit_validation(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            with SQLiteStore(path) as store:
                store.put("a.1", "x", updated_at_ms=1)
                store.put("a.2", "y", updated_at_ms=1)
                store.put("b.1", "z", updated_at_ms=1)
                out = store.dump_prefix("a.")
                self.assertEqual(set(out.keys()), {"a.1", "a.2"})
                with self.assertRaises(ValidationError):
                    store.dump_prefix(1)  # type: ignore[arg-type]
                with self.assertRaises(ValidationError):
                    store.dump_prefix("a.", limit=0)


if __name__ == "__main__":
    unittest.main()
