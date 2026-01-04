from __future__ import annotations

import ast
from fractions import Fraction
from typing import Any

from ..errors import BudgetExceededError, ValidationError


_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


class SafeArithmeticEvaluator:
    """Safely evaluate arithmetic expressions to exact Fractions.

    Supports: + - * / // % ** (with small exponent) and parentheses.
    Disallows: names, attribute access, calls, comprehensions, indexing, etc.
    """

    def __init__(
        self,
        *,
        max_nodes: int = 2_000,
        max_pow_exp: int = 1_000,
        max_num_abs: int = 10**9,
    ) -> None:
        self._max_nodes = max_nodes
        self._max_pow_exp = max_pow_exp
        self._max_num_abs = max_num_abs

    def eval(self, expr: str) -> Fraction:
        if not isinstance(expr, str) or not expr.strip():
            raise ValidationError("expr must be non-empty str")
        if len(expr) > 50_000:
            raise BudgetExceededError("expr too long")

        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError as e:
            raise ValidationError("invalid arithmetic expression") from e

        node_count = 0

        def walk(n: ast.AST) -> Fraction:
            nonlocal node_count
            node_count += 1
            if node_count > self._max_nodes:
                raise BudgetExceededError("expression too complex")

            if isinstance(n, ast.Expression):
                return walk(n.body)
            if isinstance(n, ast.Constant):
                if isinstance(n.value, bool) or n.value is None:
                    raise ValidationError("invalid constant")
                if isinstance(n.value, int):
                    if abs(n.value) > self._max_num_abs:
                        raise BudgetExceededError("number too large")
                    return Fraction(n.value)
                if isinstance(n.value, float):
                    # Convert float to Fraction via string for stability, but discourage floats.
                    s = repr(n.value)
                    if len(s) > 80:
                        raise ValidationError("float too complex")
                    return Fraction(s)
                raise ValidationError("unsupported constant type")
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, _ALLOWED_UNARYOPS):
                v = walk(n.operand)
                if isinstance(n.op, ast.USub):
                    return -v
                return v
            if isinstance(n, ast.BinOp) and isinstance(n.op, _ALLOWED_BINOPS):
                a = walk(n.left)
                b = walk(n.right)
                if isinstance(n.op, ast.Add):
                    return a + b
                if isinstance(n.op, ast.Sub):
                    return a - b
                if isinstance(n.op, ast.Mult):
                    return a * b
                if isinstance(n.op, ast.Div):
                    if b == 0:
                        raise ValidationError("division by zero")
                    return a / b
                if isinstance(n.op, ast.FloorDiv):
                    if b == 0:
                        raise ValidationError("division by zero")
                    return Fraction(a // b)
                if isinstance(n.op, ast.Mod):
                    if b == 0:
                        raise ValidationError("mod by zero")
                    return Fraction(a % b)
                if isinstance(n.op, ast.Pow):
                    if b.denominator != 1:
                        raise ValidationError("non-integer exponent not allowed")
                    exp = int(b)
                    if abs(exp) > self._max_pow_exp:
                        raise BudgetExceededError("exponent too large")
                    # Avoid huge integers by bounding base size for large exponents.
                    if abs(a.numerator) > 10_000 and abs(exp) > 50:
                        raise BudgetExceededError("power too large")
                    return a**exp
            raise ValidationError(f"unsupported syntax: {type(n).__name__}")

        return walk(tree)

