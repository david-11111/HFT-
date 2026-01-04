from __future__ import annotations

import os
import unittest
import tempfile

from metacog.storage.sqlite_store import SQLiteStore
from metacog.evolution.task_queue import TaskQueue


class TestTaskQueue(unittest.TestCase):
    def test_enqueue_dequeue_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            with SQLiteStore(path) as store:
                q = TaskQueue(store)
                t = q.enqueue("求解2x+5=11中的x", tags=["math"])
                self.assertTrue(t.task_id)
                self.assertEqual(q.size(), 1)
                t2 = q.dequeue()
                self.assertIsNotNone(t2)
                self.assertEqual(t2.prompt, "求解2x+5=11中的x")
                self.assertEqual(q.size(), 0)

    def test_peek_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.sqlite3")
            with SQLiteStore(path) as store:
                q = TaskQueue(store)
                q.enqueue("A")
                q.enqueue("B")
                peek = q.peek(limit=10)
                self.assertEqual([t.prompt for t in peek], ["A", "B"])
                q.clear()
                self.assertEqual(q.size(), 0)


if __name__ == "__main__":
    unittest.main()
