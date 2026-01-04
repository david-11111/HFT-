from __future__ import annotations

import unittest
from fractions import Fraction

from metacog.math.progressions import ProgressionSolver


class TestProgressionSolverMore(unittest.TestCase):
    def test_arithmetic_an(self) -> None:
        s = ProgressionSolver()
        sol = s.solve("等差数列 首项=2 公差=3 求第5项")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "arithmetic")
        self.assertEqual(sol.query, "an")
        self.assertEqual(sol.result, Fraction(14))

    def test_arithmetic_sn(self) -> None:
        s = ProgressionSolver()
        sol = s.solve("等差数列 a1=1 d=1 求前4项和")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertEqual(sol.query, "sn")
        self.assertEqual(sol.result, Fraction(10))

    def test_geometric_an(self) -> None:
        s = ProgressionSolver()
        sol = s.solve("geometric a1=2 r=3 an n=4")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertEqual(sol.kind, "geometric")
        self.assertEqual(sol.query, "an")
        self.assertEqual(sol.result, Fraction(54))

    def test_geometric_sn_r_equals_1(self) -> None:
        s = ProgressionSolver()
        sol = s.solve("等比数列 a1=5 r=1 求前3项和")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertEqual(sol.query, "sn")
        self.assertEqual(sol.result, Fraction(15))

    def test_reject_unknown_or_missing_params(self) -> None:
        s = ProgressionSolver()
        self.assertIsNone(s.solve(""))
        self.assertIsNone(s.solve("random text"))
        self.assertIsNone(s.solve("等差数列 首项=2 求第5项"))


if __name__ == "__main__":
    unittest.main()

