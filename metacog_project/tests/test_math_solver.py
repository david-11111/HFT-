from __future__ import annotations

import unittest

from metacog.math.solver import MathSolver


class TestMathSolver(unittest.TestCase):
    def test_arithmetic(self) -> None:
        s = MathSolver()
        sol = s.solve("2*(3+4)")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.exact, "14")

    def test_linear(self) -> None:
        s = MathSolver()
        sol = s.solve("2x+3=7")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.exact, "2")

    def test_not_math_like(self) -> None:
        s = MathSolver()
        sol = s.solve("请帮我算一下 1+1")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.exact, "2")

    def test_sequence_word_problem(self) -> None:
        s = MathSolver()
        sol = s.solve("连续的6个奇数的和等于60，这6个奇数是那6个")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "sequence")
        self.assertIn("5", sol.exact)
        self.assertIn("15", sol.exact)

    def test_system_2x2(self) -> None:
        s = MathSolver()
        sol = s.solve("2x+3y=7; x-y=1")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "system2x2")
        self.assertIn("x=2", sol.exact)
        self.assertIn("y=1", sol.exact)
        self.assertTrue(sol.certificate_verified)

    def test_quadratic_rational_roots(self) -> None:
        s = MathSolver()
        sol = s.solve("x^2-5x+6=0")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "quadratic")
        self.assertTrue(sol.certificate_verified)

    def test_progression_arithmetic_an(self) -> None:
        s = MathSolver()
        sol = s.solve("等差数列 首项=2 公差=3 求第5项")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "progression")
        self.assertEqual(sol.exact, "14")
        self.assertTrue(sol.certificate_verified)

    def test_cross_neighbors_consecutive(self) -> None:
        s = MathSolver()
        sol = s.solve("中间数字是33，左右上下的数字是多少就可以组成与33连续的数字")
        self.assertTrue(sol.ok)
        self.assertEqual(sol.kind, "neighbors")
        self.assertIn("上=31", sol.exact)
        self.assertIn("左=32", sol.exact)
        self.assertIn("右=34", sol.exact)
        self.assertIn("下=35", sol.exact)
        self.assertTrue(sol.certificate_verified)


if __name__ == "__main__":
    unittest.main()
