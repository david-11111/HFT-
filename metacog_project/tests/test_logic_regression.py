from __future__ import annotations

import unittest

from metacog.evolution.regression import run_regression_suite


class TestLogicRegression(unittest.TestCase):
    def test_regression_suite(self) -> None:
        report = run_regression_suite()
        self.assertEqual(report.failed, 0)


if __name__ == "__main__":
    unittest.main()

