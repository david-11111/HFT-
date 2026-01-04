from __future__ import annotations

import unittest

from metacog.math.safe_eval import SafeArithmeticEvaluator
from metacog.errors import BudgetExceededError, ValidationError


class TestSafeArithmeticEvaluator(unittest.TestCase):
    def test_basic_operations(self) -> None:
        e = SafeArithmeticEvaluator()
        self.assertEqual(str(e.eval("2*(3+4)")), "14")
        self.assertEqual(str(e.eval("-5+2")), "-3")
        self.assertEqual(str(e.eval("7//2")), "3")
        self.assertEqual(str(e.eval("7%2")), "1")

    def test_validation_errors(self) -> None:
        e = SafeArithmeticEvaluator()
        with self.assertRaises(ValidationError):
            e.eval("")
        with self.assertRaises(ValidationError):
            e.eval("x+1")
        with self.assertRaises(ValidationError):
            e.eval("1/0")
        with self.assertRaises(ValidationError):
            e.eval("1%0")
        with self.assertRaises(ValidationError):
            e.eval("2**(1/2)")

    def test_expr_too_long(self) -> None:
        e = SafeArithmeticEvaluator()
        with self.assertRaises(BudgetExceededError):
            e.eval("1" * 50001)

    def test_expression_too_complex(self) -> None:
        e = SafeArithmeticEvaluator(max_nodes=5)
        with self.assertRaises(BudgetExceededError):
            e.eval("1+2+3+4+5+6")

    def test_number_too_large(self) -> None:
        e = SafeArithmeticEvaluator(max_num_abs=10)
        with self.assertRaises(BudgetExceededError):
            e.eval("100")

    def test_float_handling_and_limits(self) -> None:
        e = SafeArithmeticEvaluator()
        self.assertEqual(str(e.eval("0.5+0.5")), "1")
        # Float literals are accepted but discouraged; evaluator normalizes via Fraction(repr(float)).
        self.assertEqual(str(e.eval("0.25")), "1/4")

    def test_pow_limits(self) -> None:
        e = SafeArithmeticEvaluator(max_pow_exp=3)
        with self.assertRaises(BudgetExceededError):
            e.eval("2**10")
        e2 = SafeArithmeticEvaluator()
        with self.assertRaises(BudgetExceededError):
            e2.eval("10001**100")


if __name__ == "__main__":
    unittest.main()
