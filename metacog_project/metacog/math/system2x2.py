from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from ..errors import ValidationError
from .safe_eval import SafeArithmeticEvaluator


_SPLIT_EQ = re.compile(r"[;\n，,。]+")
_EQ = re.compile(r"=")


@dataclass(frozen=True, slots=True)
class LinearSystemSolution:
    ok: bool
    x: Fraction | None
    y: Fraction | None
    reason: str
    a11: Fraction | None = None
    a12: Fraction | None = None
    b1: Fraction | None = None
    a21: Fraction | None = None
    a22: Fraction | None = None
    b2: Fraction | None = None


class LinearSystem2x2Solver:
    """Solve a 2x2 linear system:
      a11*x + a12*y = b1
      a21*x + a22*y = b2

    Input example:
      2x+3y=7; x-y=1
    """

    def __init__(self) -> None:
        self._eval = SafeArithmeticEvaluator()

    def solve(self, text: str) -> LinearSystemSolution | None:
        if not isinstance(text, str) or not text.strip():
            return None
        parts = [p.strip() for p in _SPLIT_EQ.split(text) if p.strip()]
        # Keep only pieces that look like equations.
        eqs = [p for p in parts if "=" in p]
        if len(eqs) < 2:
            return None
        eq1, eq2 = eqs[0], eqs[1]
        try:
            a11, a12, b1 = self._to_ax_by_eq(eq1)
            a21, a22, b2 = self._to_ax_by_eq(eq2)
        except Exception:
            return None

        det = a11 * a22 - a12 * a21
        if det == 0:
            return LinearSystemSolution(
                ok=False,
                x=None,
                y=None,
                reason="singular",
                a11=a11,
                a12=a12,
                b1=b1,
                a21=a21,
                a22=a22,
                b2=b2,
            )
        x = (b1 * a22 - a12 * b2) / det
        y = (a11 * b2 - b1 * a21) / det
        return LinearSystemSolution(
            ok=True,
            x=x,
            y=y,
            reason="ok",
            a11=a11,
            a12=a12,
            b1=b1,
            a21=a21,
            a22=a22,
            b2=b2,
        )

    def _to_ax_by_eq(self, eq: str) -> tuple[Fraction, Fraction, Fraction]:
        parts = _EQ.split(eq)
        if len(parts) != 2:
            raise ValidationError("equation must contain exactly one '='")
        left, right = parts[0].strip(), parts[1].strip()
        # Normalize implicit mult: 2x->2*x, 3y->3*y
        left = re.sub(r"(\d)\s*x\b", r"\1*x", left, flags=re.I)
        left = re.sub(r"(\d)\s*y\b", r"\1*y", left, flags=re.I)

        # Use substitution trick to extract coefficients:
        # f(x,y)=left-right = a*x + b*y + c. We want a,b and move c to other side.
        expr = f"({left})-({right})"
        c00 = self._eval.eval(self._subst_xy(expr, 0, 0))
        c10 = self._eval.eval(self._subst_xy(expr, 1, 0))
        c01 = self._eval.eval(self._subst_xy(expr, 0, 1))
        a = c10 - c00
        b = c01 - c00
        # a*x + b*y + c00 = 0  => a*x + b*y = -c00
        rhs = -c00
        return a, b, rhs

    def _subst_xy(self, expr: str, x: int, y: int) -> str:
        s = re.sub(r"\bx\b", str(int(x)), expr, flags=re.I)
        s = re.sub(r"\by\b", str(int(y)), s, flags=re.I)
        return s

