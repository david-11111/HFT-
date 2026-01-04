from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from ..errors import ValidationError
from .safe_eval import SafeArithmeticEvaluator


_EQ = re.compile(r"=")
_XTERM = re.compile(r"(?P<coef>[+-]?\s*\d*)\s*x\b", re.I)


@dataclass(frozen=True, slots=True)
class LinearSolution:
    ok: bool
    x: Fraction | None
    reason: str


class LinearEquationSolver:
    """Solve simple 1-variable linear equations in x from plain text like:
    - 2x+3=7
    - 3*x - 1 = 2
    """

    def __init__(self) -> None:
        self._eval = SafeArithmeticEvaluator()

    def solve(self, eq: str) -> LinearSolution:
        if not isinstance(eq, str) or not eq.strip():
            raise ValidationError("eq must be non-empty str")
        # Only one '='
        parts = _EQ.split(eq)
        if len(parts) != 2:
            raise ValidationError("equation must contain exactly one '='")
        left, right = parts[0].strip(), parts[1].strip()
        a1, b1 = self._to_ax_plus_b(left)
        a2, b2 = self._to_ax_plus_b(right)
        # a1*x + b1 = a2*x + b2  => (a1-a2)*x = (b2-b1)
        a = a1 - a2
        b = b2 - b1
        if a == 0:
            if b == 0:
                return LinearSolution(ok=False, x=None, reason="infinite_solutions")
            return LinearSolution(ok=False, x=None, reason="no_solution")
        return LinearSolution(ok=True, x=b / a, reason="ok")

    def _to_ax_plus_b(self, expr: str) -> tuple[Fraction, Fraction]:
        # Replace implicit multiplication like "2x" -> "2*x"
        s = re.sub(r"(\d)\s*x\b", r"\1*x", expr, flags=re.I)
        # Extract coefficient of x by substituting x=1 and x=0:
        # f(x)=a*x+b  => f(1)-f(0)=a, f(0)=b
        f0 = self._eval.eval(self._subst_x(s, 0))
        f1 = self._eval.eval(self._subst_x(s, 1))
        a = f1 - f0
        b = f0
        return a, b

    def _subst_x(self, expr: str, value: int) -> str:
        # Replace occurrences of 'x' with the integer value, guarding word boundary.
        return re.sub(r"\bx\b", str(int(value)), expr, flags=re.I)

