from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any
import re

from ..errors import ValidationError
from ..util.text import truncate_end
from ..util.timebox import Deadline
from .safe_eval import SafeArithmeticEvaluator
from .linear import LinearEquationSolver
from .word_problems import ChineseCrossConsecutiveProblemSolver, ChineseSequenceProblemSolver
from .certificate import (
    ProofCertificate,
    make_arithmetic_certificate,
    make_linear_certificate,
    make_sequence_certificate,
    make_neighbors_certificate,
    make_system2x2_certificate,
    make_quadratic_certificate,
    make_progression_certificate,
    verify_certificate,
)
from .system2x2 import LinearSystem2x2Solver
from .quadratic import QuadraticEquationSolver
from .progressions import ProgressionSolver


_HAS_EQ = re.compile(r"=")
_ARITH_CHARS = re.compile(r"^[0-9\s\+\-\*\/\%\(\)\.\=xX]+$")
_MATH_SUBSTR = re.compile(r"[0-9xX+\-*/%().= \t]{3,}")
_MATH_SUBSTR_QUAD = re.compile(r"[0-9xX+\-*/%().= \t\^]{3,}")


@dataclass(frozen=True, slots=True)
class MathSolution:
    ok: bool
    kind: str  # arithmetic|linear|unknown
    answer: str
    exact: str
    steps: list[str]
    error: str | None = None
    certificate: dict[str, Any] | None = None
    certificate_verified: bool | None = None
    certificate_failures: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "answer": self.answer,
            "exact": self.exact,
            "steps": list(self.steps),
            "error": self.error,
            "certificate": self.certificate,
            "certificate_verified": self.certificate_verified,
            "certificate_failures": self.certificate_failures,
        }


def _format_fraction(x: Fraction) -> tuple[str, str]:
    if x.denominator == 1:
        s = str(x.numerator)
        return s, s
    # exact "p/q", approximate decimal with 12 digits
    exact = f"{x.numerator}/{x.denominator}"
    approx = f"{float(x):.12g}"
    return approx, exact


class MathSolver:
    """A safe deterministic solver for small arithmetic and 1-variable linear equations."""

    def __init__(self) -> None:
        self._eval = SafeArithmeticEvaluator()
        self._lin = LinearEquationSolver()
        self._wp = ChineseSequenceProblemSolver()
        self._wp_cross = ChineseCrossConsecutiveProblemSolver()
        self._sys2 = LinearSystem2x2Solver()
        self._quad = QuadraticEquationSolver()
        self._prog = ProgressionSolver()

    def solve(self, text: str, *, deadline: Deadline | None = None) -> MathSolution:
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("text must be non-empty str")
        t = text.strip()
        if len(t) > 100_000:
            return MathSolution(
                ok=False,
                kind="unknown",
                answer="",
                exact="",
                steps=[],
                error="input_too_long",
            )
        if deadline:
            deadline.check(hint="math solver start")

        # First try supported word problems (Chinese).
        wp = self._wp.solve(t)
        if wp is not None:
            if not wp.ok:
                return MathSolution(
                    ok=False,
                    kind="sequence",
                    answer="",
                    exact="",
                    steps=["识别为连续奇偶数求和问题。", f"无解/不满足条件：{wp.reason}"],
                    error=wp.reason,
                )
            values = wp.values
            steps = [
                "识别为连续奇偶数求和问题。",
                f"平均数 = 和 / 个数 = {wp.total}/{wp.n} = {wp.total // wp.n}",
                "以平均数为中心，按公差 2 构造连续序列。",
                f"得到序列：{', '.join(str(x) for x in values)}",
            ]
            parity = "odd" if "odd" in wp.kind else "even" if "even" in wp.kind else ("odd" if (values and values[0] % 2) else "even")
            cert = make_sequence_certificate(n=wp.n, total=wp.total, parity=parity, values=values)
            okc, fails, _ = verify_certificate(cert)
            return MathSolution(
                ok=True,
                kind="sequence",
                answer=", ".join(str(x) for x in values),
                exact=", ".join(str(x) for x in values),
                steps=steps,
                certificate=cert.to_dict(),
                certificate_verified=okc,
                certificate_failures=fails,
            )

        cross = self._wp_cross.solve(t)
        if cross is not None:
            steps = [
                "识别为十字/九宫格连续数填空问题。",
                f"中心数 N={cross.center}，连续的 5 个数是：N-2, N-1, N, N+1, N+2。",
                "采用固定布局：上=N-2，左=N-1，右=N+1，下=N+2。",
            ]
            ans = f"上={cross.up}, 左={cross.left}, 右={cross.right}, 下={cross.down}"
            cert = make_neighbors_certificate(
                center=cross.center,
                up=cross.up,
                left=cross.left,
                right=cross.right,
                down=cross.down,
            )
            okc, fails, _ = verify_certificate(cert)
            return MathSolution(
                ok=True,
                kind="neighbors",
                answer=ans,
                exact=ans,
                steps=steps,
                certificate=cert.to_dict(),
                certificate_verified=okc,
                certificate_failures=fails,
            )

        # 2x2 system can contain y and separators, handle early on raw text.
        sys = self._sys2.solve(t)
        if sys is not None:
            if not sys.ok or sys.x is None or sys.y is None:
                return MathSolution(
                    ok=False,
                    kind="system2x2",
                    answer="",
                    exact="",
                    steps=["识别为二元一次方程组。", f"无唯一解：{sys.reason}"],
                    error=sys.reason,
                )
            ax, ex = _format_fraction(sys.x)
            ay, ey = _format_fraction(sys.y)
            steps = ["识别为二元一次方程组。", f"解得 x={ex}, y={ey}"]
            cert = make_system2x2_certificate(
                a11=str(sys.a11),
                a12=str(sys.a12),
                b1=str(sys.b1),
                a21=str(sys.a21),
                a22=str(sys.a22),
                b2=str(sys.b2),
                x_exact=ex,
                y_exact=ey,
            )
            okc, fails, _ = verify_certificate(cert)
            return MathSolution(
                ok=True,
                kind="system2x2",
                answer=f"x={ax}, y={ay}",
                exact=f"x={ex}, y={ey}",
                steps=steps,
                certificate=cert.to_dict(),
                certificate_verified=okc,
                certificate_failures=fails,
            )

        # Quadratic may use '^2' and is not matched by arithmetic whitelist; handle early.
        if re.search(r"\bx\s*(\^\s*2|\*\*\s*2)\b", t, flags=re.I):
            # Extract a quadratic-looking substring (allow '^').
            m = _MATH_SUBSTR_QUAD.search(t)
            candidate = m.group(0).strip() if m else t
            q = self._quad.solve(candidate)
            if q.ok and q.roots and q.a is not None and q.b is not None and q.c is not None:
                r1, r2 = q.roots
                a1, e1 = _format_fraction(r1)
                a2, e2 = _format_fraction(r2)
                steps = [
                    "识别为一元二次方程（仅支持有理根）。",
                    f"系数: a={q.a}, b={q.b}, c={q.c}",
                    f"解得根: {e1}, {e2}",
                ]
                cert = make_quadratic_certificate(
                    equation=candidate,
                    a=str(q.a),
                    b=str(q.b),
                    c=str(q.c),
                    roots=[e1, e2],
                )
                okc, fails, _ = verify_certificate(cert)
                return MathSolution(
                    ok=True,
                    kind="quadratic",
                    answer=f"{a1}, {a2}",
                    exact=f"{e1}, {e2}",
                    steps=steps,
                    certificate=cert.to_dict(),
                    certificate_verified=okc,
                    certificate_failures=fails,
                )

        # Progressions
        prog = self._prog.solve(t)
        if prog is not None and prog.ok and prog.result is not None:
            if deadline:
                deadline.check(hint="progression solve")
            res = prog.result
            approx, exact = _format_fraction(res)
            steps = [
                f"识别为{('等差' if prog.kind=='arithmetic' else '等比')}数列问题。",
                f"参数: a1={prog.a1}, n={prog.n}, {('d' if prog.kind=='arithmetic' else 'r')}={prog.d or prog.r}",
                f"求解: {prog.query} = {exact}",
            ]
            param = str(prog.d) if prog.kind == "arithmetic" else str(prog.r)
            cert = make_progression_certificate(
                kind=prog.kind,
                a1=str(prog.a1),
                n=int(prog.n or 0),
                param=param,
                query=str(prog.query),
                result=exact,
            )
            okc, fails, _ = verify_certificate(cert)
            return MathSolution(
                ok=True,
                kind="progression",
                answer=approx,
                exact=exact,
                steps=steps,
                certificate=cert.to_dict(),
                certificate_verified=okc,
                certificate_failures=fails,
            )

        # For arithmetic/linear, allow extracting a math-like substring from natural language wrappers.
        if not _ARITH_CHARS.match(t):
            m = _MATH_SUBSTR.search(t)
            if m:
                candidate = m.group(0).strip()
                if _ARITH_CHARS.match(candidate):
                    t = candidate
        if not _ARITH_CHARS.match(t):
            return MathSolution(ok=False, kind="unknown", answer="", exact="", steps=[], error="not_math_like")

        try:
            if _HAS_EQ.search(t):
                if deadline:
                    deadline.check(hint="linear solve")
                sol = self._lin.solve(t)
                if not sol.ok or sol.x is None:
                    return MathSolution(
                        ok=False,
                        kind="linear",
                        answer="",
                        exact="",
                        steps=["无法得到唯一解。", f"原因: {sol.reason}"],
                        error=sol.reason,
                    )
                approx, exact = _format_fraction(sol.x)
                steps = [
                    "识别为一元一次方程。",
                    "将方程整理为 ax=b 形式并求解。",
                    f"解得 x = {exact}",
                ]
                cert = make_linear_certificate(equation=t, x_exact=exact)
                okc, fails, _ = verify_certificate(cert)
                return MathSolution(
                    ok=True,
                    kind="linear",
                    answer=approx,
                    exact=exact,
                    steps=steps,
                    certificate=cert.to_dict(),
                    certificate_verified=okc,
                    certificate_failures=fails,
                )

            if deadline:
                deadline.check(hint="arithmetic eval")
            val = self._eval.eval(t)
            approx, exact = _format_fraction(val)
            steps = ["识别为算术表达式。", f"计算得到结果 = {exact}"]
            cert = make_arithmetic_certificate(expr=t, exact=exact)
            okc, fails, _ = verify_certificate(cert)
            return MathSolution(
                ok=True,
                kind="arithmetic",
                answer=approx,
                exact=exact,
                steps=steps,
                certificate=cert.to_dict(),
                certificate_verified=okc,
                certificate_failures=fails,
            )
        except Exception as e:
            return MathSolution(
                ok=False,
                kind="unknown",
                answer="",
                exact="",
                steps=["求解失败。", truncate_end(str(e), max_chars=200)],
                error=type(e).__name__,
            )
