from __future__ import annotations

import unittest

from metacog.engine import MetacogEngine


class TestEngineEvolve(unittest.TestCase):
    def test_evolve_once_returns_report(self) -> None:
        e = MetacogEngine()
        try:
            out = e.evolve_once("请输出包含安全与测试章节。")
            self.assertIn("report", out)
            self.assertIn("active", out)
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()

