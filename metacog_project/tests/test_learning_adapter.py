from __future__ import annotations

import os
import tempfile
import unittest

from metacog.config import MetacogConfig, StorageConfig
from metacog.learning.feedback import Feedback
from metacog.learning.learner import LearningAdapter
from metacog.storage.sqlite_store import SQLiteStore


class TestLearningAdapter(unittest.TestCase):
    def test_no_store_no_persist(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False, path="ignored.sqlite3"))
        la = LearningAdapter(cfg, store=None)
        s0 = la.state()
        la.apply_feedback(Feedback(label="good"))
        s1 = la.state()
        self.assertEqual(s1.total_feedback, s0.total_feedback + 1)

    def test_load_invalid_weights_json_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            with SQLiteStore(db) as store:
                store.put("learning.weights.v1", "not json", updated_at_ms=1)
                store.put("learning.count.v1", "12", updated_at_ms=1)
                la = LearningAdapter(cfg, store)
                st = la.state()
                # Invalid weights JSON causes a full load abort (conservative), so count is not applied.
                self.assertEqual(st.total_feedback, 0)
                # Should keep default weights (no exception).
                self.assertIsNotNone(st.weights)

    def test_load_valid_weights_and_count(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            with SQLiteStore(db) as store:
                # Valid persisted weights
                store.put(
                    "learning.weights.v1",
                    '{"clarity":1.0,"completeness":1.0,"correctness":1.0,"safety":2.0,"protocol_compliance":1.0,"context_fit":1.0}',
                    updated_at_ms=1,
                )
                store.put("learning.count.v1", "12", updated_at_ms=1)
                la = LearningAdapter(cfg, store)
                st = la.state()
                self.assertEqual(st.total_feedback, 12)
                self.assertEqual(st.weights.safety, 2.0)

    def test_persist_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            with SQLiteStore(db) as store:
                la = LearningAdapter(cfg, store)
                la.apply_feedback(Feedback(label="unsafe"))
                la.apply_feedback(Feedback(label="incomplete"))
                la.apply_feedback(Feedback(label="incorrect"))
                la.apply_feedback(Feedback(label="unclear"))
                la.apply_feedback(Feedback(label="bad"))
                la.apply_feedback(Feedback(label="good"))
                st1 = la.state()
                self.assertEqual(st1.total_feedback, 6)

            # Reload from disk
            with SQLiteStore(db) as store2:
                la2 = LearningAdapter(cfg, store2)
                st2 = la2.state()
                self.assertEqual(st2.total_feedback, 6)
                # At least one weight should differ from default due to updates
                self.assertNotEqual(st2.weights.safety, cfg.weights.safety)


if __name__ == "__main__":
    unittest.main()
