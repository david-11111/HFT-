from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from ..errors import ValidationError


_INT = re.compile(r"(-?\d+)")


@dataclass(frozen=True, slots=True)
class ProgressionSolution:
    ok: bool
    kind: str  # arithmetic|geometric
    result: Fraction | None
    reason: str
    n: int | None = None
    a1: Fraction | None = None
    d: Fraction | None = None
    r: Fraction | None = None
    query: str | None = None  # an|sn


class ProgressionSolver:
    """Solve simple progression word problems (Chinese/English minimal patterns).

    Supported patterns:
    - 等差数列 首项=2 公差=3 求第5项
    - 等差数列 a1=2 d=3 求前5项和
    - 等比数列 a1=2 r=3 求第4项
    - 等比数列 a1=2 r=3 求前4项和
    """

    def solve(self, text: str) -> ProgressionSolution | None:
        if not isinstance(text, str) or not text.strip():
            return None
        t = text.strip().replace("，", " ").replace("。", " ")
        is_arith = ("等差" in t) or bool(re.search(r"\barithmetic\b", t, re.I))
        is_geom = ("等比" in t) or bool(re.search(r"\bgeometric\b", t, re.I))
        if not (is_arith ^ is_geom):
            return None

        a1 = _find_param(t, ("首项", "a1"))
        d = _find_param(t, ("公差", "d")) if is_arith else None
        r = _find_param(t, ("公比", "r")) if is_geom else None
        n = _find_int_after(t, ("第", "n=", "n=")) or _find_int_after(t, ("前",))
        if a1 is None or n is None or n <= 0:
            return None

        query = None
        if "前" in t and "和" in t:
            query = "sn"
        elif "第" in t and ("项" in t or "项数" in t):
            query = "an"
        elif "sn" in t.lower():
            query = "sn"
        elif "an" in t.lower():
            query = "an"
        else:
            # default to an
            query = "an"

        if is_arith:
            if d is None:
                return None
            if query == "an":
                res = a1 + (n - 1) * d
                return ProgressionSolution(ok=True, kind="arithmetic", result=res, reason="ok", n=n, a1=a1, d=d, query=query)
            # sn
            an = a1 + (n - 1) * d
            res = Fraction(n) * (a1 + an) / 2
            return ProgressionSolution(ok=True, kind="arithmetic", result=res, reason="ok", n=n, a1=a1, d=d, query=query)

        # geometric
        if r is None:
            return None
        if query == "an":
            res = a1 * (r ** (n - 1))
            return ProgressionSolution(ok=True, kind="geometric", result=res, reason="ok", n=n, a1=a1, r=r, query=query)
        if r == 1:
            res = Fraction(n) * a1
        else:
            res = a1 * (r**n - 1) / (r - 1)
        return ProgressionSolution(ok=True, kind="geometric", result=res, reason="ok", n=n, a1=a1, r=r, query=query)


def _find_param(text: str, keys: tuple[str, ...]) -> Fraction | None:
    for k in keys:
        m = re.search(re.escape(k) + r"\s*[=:：]?\s*(-?\d+)(?:/(\d+))?", text, flags=re.I)
        if m:
            a = int(m.group(1))
            b = m.group(2)
            return Fraction(a, int(b)) if b else Fraction(a)
    return None


def _find_int_after(text: str, prefixes: tuple[str, ...]) -> int | None:
    for p in prefixes:
        m = re.search(re.escape(p) + r"\s*([0-9]+)", text)
        if m:
            return int(m.group(1))
    return None
