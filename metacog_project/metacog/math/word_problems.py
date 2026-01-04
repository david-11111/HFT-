from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any
import re

from ..errors import ValidationError


_INT = re.compile(r"(-?\d+)")
_CN_DIGIT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


def _parse_small_int(token: str) -> int | None:
    token = token.strip()
    if not token:
        return None
    m = _INT.fullmatch(token)
    if m:
        return int(m.group(1))
    # Minimal Chinese numerals: 1..99-ish (十, 二十, 二十三)
    if all(ch in _CN_DIGIT for ch in token):
        if token == "十":
            return 10
        if token.endswith("十") and len(token) == 2:
            return _CN_DIGIT[token[0]] * 10
        if "十" in token:
            idx = token.index("十")
            left = token[:idx]
            right = token[idx + 1 :]
            tens = 1 if left == "" else _CN_DIGIT.get(left, 0)
            ones = 0 if right == "" else _CN_DIGIT.get(right, 0)
            return tens * 10 + ones
        return _CN_DIGIT.get(token)
    return None


@dataclass(frozen=True, slots=True)
class SequenceSolution:
    ok: bool
    kind: str  # consecutive_odds|consecutive_evens
    n: int
    total: int
    values: list[int]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "n": self.n,
            "total": self.total,
            "values": self.values,
            "reason": self.reason,
        }


class ChineseSequenceProblemSolver:
    """Solve small Chinese word problems about consecutive odds/evens sum.

    Patterns:
    - 连续的6个奇数的和等于60
    - 连续6个偶数的和为42
    """

    def solve(self, text: str) -> SequenceSolution | None:
        if not isinstance(text, str):
            raise ValidationError("text must be str")
        t = text.strip()
        if not t:
            return None

        if "连续" not in t or "和" not in t:
            return None

        is_odd = "奇数" in t
        is_even = "偶数" in t
        if not (is_odd ^ is_even):
            return None

        # Extract N near "个"
        n = None
        m = re.search(r"连续[的\s]*([零一二两三四五六七八九十\d]{1,6})\s*个", t)
        if m:
            n = _parse_small_int(m.group(1))
        # Extract total near "等于/为/是"
        total = None
        m2 = re.search(r"(等于|为|是)\s*([零一二两三四五六七八九十\d]{1,10})", t)
        if m2:
            total = _parse_small_int(m2.group(2))

        if n is None or total is None:
            return None
        if n <= 0:
            return SequenceSolution(
                ok=False,
                kind="consecutive_odds" if is_odd else "consecutive_evens",
                n=n,
                total=total,
                values=[],
                reason="invalid_n",
            )

        return self._solve_consecutive_by_parity(n=n, total=total, odd=is_odd)

    def _solve_consecutive_by_parity(self, *, n: int, total: int, odd: bool) -> SequenceSolution:
        kind = "consecutive_odds" if odd else "consecutive_evens"
        # Average must be total/n
        if total % n != 0:
            return SequenceSolution(ok=False, kind=kind, n=n, total=total, values=[], reason="non_integer_average")
        mid = total // n
        # offsets: 2*i-(n-1) -> arithmetic progression step 2
        values = [mid + (2 * i - (n - 1)) for i in range(n)]
        # Enforce parity
        if odd and any(v % 2 == 0 for v in values):
            return SequenceSolution(ok=False, kind=kind, n=n, total=total, values=[], reason="parity_mismatch")
        if (not odd) and any(v % 2 != 0 for v in values):
            return SequenceSolution(ok=False, kind=kind, n=n, total=total, values=[], reason="parity_mismatch")
        if sum(values) != total:
            return SequenceSolution(ok=False, kind=kind, n=n, total=total, values=[], reason="sum_mismatch")
        return SequenceSolution(ok=True, kind=kind, n=n, total=total, values=values, reason="ok")


@dataclass(frozen=True, slots=True)
class CrossConsecutiveSolution:
    ok: bool
    center: int
    up: int
    left: int
    right: int
    down: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "center": self.center,
            "up": self.up,
            "left": self.left,
            "right": self.right,
            "down": self.down,
            "reason": self.reason,
        }


class ChineseCrossConsecutiveProblemSolver:
    """Solve simple 'cross' consecutive-number word problems in Chinese.

    Example:
    - 中间数字是33，左右上下的数字是多少就可以组成与33连续的数字

    Interpretation (deterministic):
    - With center = N, pick neighbors {N-2, N-1, N+1, N+2}
      and output a fixed layout: up=N-2, left=N-1, right=N+1, down=N+2.
    """

    _CENTER = re.compile(r"中间(?:的)?(?:数字)?\s*(?:是|为)\s*([零一二两三四五六七八九十\d]{1,10})")

    def solve(self, text: str) -> CrossConsecutiveSolution | None:
        if not isinstance(text, str):
            raise ValidationError("text must be str")
        t = text.strip()
        if not t:
            return None

        # Require strong cues to avoid false positives.
        if "中间" not in t or "连续" not in t:
            return None
        if not (("左右" in t or ("左" in t and "右" in t)) and ("上下" in t or ("上" in t and "下" in t))):
            return None

        m = self._CENTER.search(t)
        if not m:
            m2 = re.search(r"([零一二两三四五六七八九十\d]{1,10})", t)
            if not m2:
                return None
            center = _parse_small_int(m2.group(1))
        else:
            center = _parse_small_int(m.group(1))

        if center is None:
            return None

        up = center - 2
        left = center - 1
        right = center + 1
        down = center + 2
        return CrossConsecutiveSolution(
            ok=True,
            center=center,
            up=up,
            left=left,
            right=right,
            down=down,
            reason="ok",
        )
