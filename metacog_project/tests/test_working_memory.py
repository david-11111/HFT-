from __future__ import annotations

import time
import unittest

from metacog.context.memory_store import WorkingMemory
from metacog.errors import BudgetExceededError, ValidationError
from metacog.util.limits import SizeBudget


class TestWorkingMemory(unittest.TestCase):
    def test_init_validates_default_ttl(self) -> None:
        with self.assertRaises(ValidationError):
            WorkingMemory(budget=SizeBudget(max_items=1, max_chars=10), default_ttl_s=0)

    def test_put_get_and_eviction(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=3, max_chars=1000), default_ttl_s=None)
        wm.put("a", "1")
        wm.put("b", "2")
        wm.put("c", "3")
        self.assertEqual(wm.get("a"), "1")
        wm.put("d", "4")
        # LRU eviction should have removed "b" (least recently used)
        self.assertIsNone(wm.get("b"))
        self.assertEqual(wm.get("c"), "3")
        self.assertEqual(wm.get("d"), "4")

    def test_put_validation_and_value_budget(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=3, max_chars=1000), default_ttl_s=None)
        with self.assertRaises(ValidationError):
            wm.put("", "x")
        with self.assertRaises(ValidationError):
            wm.put("k", 123)  # type: ignore[arg-type]
        with self.assertRaises(BudgetExceededError):
            wm.put("k", "x" * 200_001)
        with self.assertRaises(ValidationError):
            wm.put("k", "x", ttl_s=0)

    def test_delete_and_get_validation(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=3, max_chars=1000), default_ttl_s=None)
        wm.put("a", "1")
        wm.delete("a")
        self.assertIsNone(wm.get("a"))
        with self.assertRaises(ValidationError):
            wm.get("")
        with self.assertRaises(ValidationError):
            wm.delete("")

    def test_search_and_limits(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=10, max_chars=1000), default_ttl_s=None)
        wm.put("k1", "hello")
        wm.put("k2", "world")
        out = wm.search("o", limit=10)
        self.assertGreaterEqual(len(out), 1)
        with self.assertRaises(ValidationError):
            wm.search("")
        with self.assertRaises(ValidationError):
            wm.search("x", limit=0)

    def test_ttl_expiry(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=10, max_chars=1000), default_ttl_s=None)
        wm.put("x", "y", ttl_s=0.05)
        self.assertEqual(wm.get("x"), "y")
        time.sleep(0.08)
        self.assertIsNone(wm.get("x"))

    def test_default_ttl_is_applied(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=10, max_chars=1000), default_ttl_s=0.05)
        wm.put("x", "y")
        time.sleep(0.08)
        self.assertIsNone(wm.get("x"))

    def test_evict_by_char_budget(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=100, max_chars=10), default_ttl_s=None)
        wm.put("a", "12345")
        wm.put("b", "12345")
        wm.put("c", "12345")
        snap = wm.snapshot()
        self.assertLessEqual(snap["chars"], 10)

    def test_snapshot_bounded(self) -> None:
        wm = WorkingMemory(budget=SizeBudget(max_items=1000, max_chars=10000), default_ttl_s=None)
        for i in range(200):
            wm.put(f"k{i}", "v" * 20)
        snap = wm.snapshot()
        self.assertIn("items", snap)
        self.assertLessEqual(len(snap["items"]), 100)


if __name__ == "__main__":
    unittest.main()
