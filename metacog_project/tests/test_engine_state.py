from __future__ import annotations

import unittest

from metacog.engine import MetacogEngine


class TestEngineState(unittest.TestCase):
    def test_state_snapshot_shape(self) -> None:
        e = MetacogEngine()
        try:
            _ = e.process_input_safe("请输出自我描述。要求安全。")
            snap = e.state_snapshot()
            self.assertIn("learning", snap)
            self.assertIn("context", snap)
            self.assertIn("memory", snap)
            self.assertIn("circuit_breaker", snap)
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()

