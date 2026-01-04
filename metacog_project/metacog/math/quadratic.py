from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from ..errors import ValidationError
from .safe_eval import SafeArithmeticEvaluator


_EQ = re.compile(r"=")


@dataclass(frozen=True, slots=True)
class QuadraticSolution:
    ok: bool
    roots: tuple[Fraction, Fraction] | None
    reason: str
    a: Fraction | None = None
    b: Fraction | None = None
    c: Fraction | None = None


class QuadraticEquationSolver:
    """Solve quadratic equations with rational roots: ax^2 + bx + c = 0.

    Supported input styles (best-effort):
    - x^2-5x+6=0
    - 2*x**2 + 3*x - 2 = 0
    - (x^2-1)=0
    Limits: only returns solutions when discriminant is a perfect square and roots are rational.
    """

    def __init__(self) -> None:
        self._eval = SafeArithmeticEvaluator(max_pow_exp=50)

    def solve(self, eq: str) -> QuadraticSolution:
        if not isinstance(eq, str) or not eq.strip():
            raise ValidationError("eq must be non-empty str")
        parts = _EQ.split(eq)
        if len(parts) != 2:
            raise ValidationError("equation must contain exactly one '='")
        left, right = parts[0].strip(), parts[1].strip()
        # Move all to left: f(x) = left - right
        f = f"({left})-({right})"

        # Normalize caret power: x^2 -> x**2
        f = re.sub(r"\bx\s*\^\s*2\b", "x**2", f, flags=re.I)
        # Normalize implicit multiplication: 2x -> 2*x
        f = re.sub(r"(\d)\s*x\b", r"\1*x", f, flags=re.I)
        # Normalize unary x: +x/-x -> +1*x/-1*x (helps substitution/AST parse)
        f = re.sub(r"(?<![\w])\+x\b", "+1*x", f, flags=re.I)
        f = re.sub(r"(?<![\w])-x\b", "-1*x", f, flags=re.I)
        # Reject higher powers
        if re.search(r"\bx\s*\*\*\s*[3-9]\b", f, flags=re.I):
            return QuadraticSolution(ok=False, roots=None, reason="degree_gt_2")

        # Solve by sampling f(0), f(1), f(-1), f(2) to reconstruct a,b,c:
        # f(x)=a x^2 + b x + c
        c = self._eval.eval(self._subst_x(f, 0))
        f1 = self._eval.eval(self._subst_x(f, 1))
        f_1 = self._eval.eval(self._subst_x(f, -1))
        f2 = self._eval.eval(self._subst_x(f, 2))

        # b = (f(1)-f(-1))/2
        b = (f1 - f_1) / 2
        # a = f(1)-b-c
        a = f1 - b - c

        if a == 0:
            return QuadraticSolution(ok=False, roots=None, reason="not_quadratic", a=a, b=b, c=c)

        # discriminant D=b^2-4ac
        D = b * b - 4 * a * c
        if D < 0:
            return QuadraticSolution(ok=False, roots=None, reason="no_real_roots", a=a, b=b, c=c)
        # Only allow perfect square discriminant for rational roots.
        if D.denominator != 1:
            return QuadraticSolution(ok=False, roots=None, reason="non_square_discriminant", a=a, b=b, c=c)
        n = D.numerator
        s = _isqrt_exact(n)
        if s is None:
            return QuadraticSolution(ok=False, roots=None, reason="non_square_discriminant", a=a, b=b, c=c)
        sqrtD = Fraction(s)

        # roots: (-b ± sqrtD) / (2a)
        r1 = (-b + sqrtD) / (2 * a)
        r2 = (-b - sqrtD) / (2 * a)
        return QuadraticSolution(ok=True, roots=(r1, r2), reason="ok", a=a, b=b, c=c)

    def _subst_x(self, expr: str, value: int) -> str:
        # Replace 'x' as a whole word.
        # Always parenthesize to avoid precedence surprises like: -1**2 == -(1**2)
        return re.sub(r"\bx\b", f"({int(value)})", expr, flags=re.I)


def _isqrt_exact(n: int) -> int | None:
    if n < 0:
        return None
    x = int(n**0.5)
    while (x + 1) * (x + 1) <= n:
        x += 1
    while x * x > n:
        x -= 1
    return x if x * x == n else None
