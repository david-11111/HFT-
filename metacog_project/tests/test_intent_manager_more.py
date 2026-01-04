from __future__ import annotations

import time
import unittest

from metacog.errors import ValidationError
from metacog.intent.intent import Intent
from metacog.intent.manager import IntentManager


class TestIntentManagerMore(unittest.TestCase):
    def test_history_trimming(self) -> None:
        m = IntentManager(max_history=2)
        i1 = Intent(intent_id="1", intent_type="request", summary="a", confidence=0.5)
        i2 = Intent(intent_id="2", intent_type="request", summary="b", confidence=0.5)
        i3 = Intent(intent_id="3", intent_type="request", summary="c", confidence=0.5)
        m.set_active(i1)
        m.set_active(i2)
        m.set_active(i3)
        hist = m.history()
        self.assertEqual([x.intent_id for x in hist], ["2", "3"])

    def test_update_status_validation_and_not_found(self) -> None:
        m = IntentManager()
        i = Intent(intent_id="x", intent_type="request", summary="a", confidence=0.5)
        m.set_active(i)
        with self.assertRaises(ValidationError):
            m.update_status("", "open")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            m.update_status("x", "nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            m.update_status("missing", "open")
        before = m.active().updated_at_ms  # type: ignore[union-attr]
        time.sleep(0.001)
        m.update_status("x", "done")
        self.assertEqual(m.active().status, "done")  # type: ignore[union-attr]
        self.assertGreaterEqual(m.active().updated_at_ms, before)  # type: ignore[union-attr]

    def test_tag_active(self) -> None:
        m = IntentManager()
        # No active intent: no-op
        m.tag_active(["t1"])

        i = Intent(intent_id="x", intent_type="request", summary="a", confidence=0.5)
        m.set_active(i)
        m.tag_active(["t1", "t2"])
        a = m.active()
        self.assertIsNotNone(a)
        self.assertIn("t1", a.tags)
        self.assertIn("t2", a.tags)
        with self.assertRaises(ValidationError):
            m.tag_active(["" * 0])  # invalid empty
        with self.assertRaises(ValidationError):
            m.tag_active(["x" * 100])


if __name__ == "__main__":
    unittest.main()

