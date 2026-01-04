from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.protocol.state_sync import StateSync


class TestStateSync(unittest.TestCase):
    def test_make_state_smoke(self) -> None:
        ss = StateSync(protocol_version="1.0")
        env = ss.make_state(role="system", state={"ok": True}, trace_id="t1")
        self.assertEqual(env.message_type, "event")
        self.assertEqual(env.role, "system")
        self.assertEqual(env.trace_id, "t1")
        self.assertEqual(env.payload.get("text"), "state_sync")
        self.assertIn("ts_ms", env.payload)

    def test_make_error_smoke(self) -> None:
        ss = StateSync(protocol_version="1.0")
        env = ss.make_error(role="agent", error_code="E_BAD", message="oops", trace_id="t2")
        self.assertEqual(env.message_type, "error")
        self.assertEqual(env.role, "agent")
        self.assertEqual(env.trace_id, "t2")
        self.assertEqual(env.payload.get("text"), "error")
        self.assertEqual(env.payload.get("error_code"), "E_BAD")

    def test_reject_invalid_role(self) -> None:
        ss = StateSync(protocol_version="1.0")
        with self.assertRaises(ValidationError):
            ss.make_state(role="bot", state={})


if __name__ == "__main__":
    unittest.main()

