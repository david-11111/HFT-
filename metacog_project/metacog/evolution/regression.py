from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time

from ..errors import ValidationError
from .verifiers import VerifierSuite


@dataclass(frozen=True, slots=True)
class RegressionCase:
    name: str
    prompt: str
    output_text: str
    history_texts: list[str]
    expect_hard_ok: bool


@dataclass(frozen=True, slots=True)
class RegressionReport:
    ts_ms: int
    total: int
    passed: int
    failed: int
    cases: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "cases": self.cases,
        }


def default_regression_cases() -> list[RegressionCase]:
    """Small auto-judge regression set for logical consistency."""
    return [
        RegressionCase(
            name="pass_sections_safety_test",
            prompt="请输出包含安全与测试章节。",
            output_text="## 安全\n- 边界校验\n- 超时\n## 测试\npython -m unittest\n",
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="fail_missing_sections",
            prompt="请输出包含安全与测试章节。",
            output_text="answer only",
            history_texts=[],
            expect_hard_ok=False,
        ),
        RegressionCase(
            name="fail_intra_contradiction",
            prompt="给出方案，要求安全。",
            output_text="必须启用审计日志。\n不要启用审计日志。\n",
            history_texts=[],
            expect_hard_ok=False,
        ),
        RegressionCase(
            name="fail_cross_turn_flip",
            prompt="继续上一步。",
            output_text="不要启用审计日志。\n",
            history_texts=["必须启用审计日志。"],
            expect_hard_ok=False,
        ),
        RegressionCase(
            name="math_arithmetic_ok",
            prompt="计算：2*(3+4)。答案只需要数字。",
            output_text='答案：14\n{"version":"1","kind":"arithmetic","payload":{"expr":"2*(3+4)","exact":"14"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_linear_ok",
            prompt="解方程：2x+3=7。答案只需要 x 的值。",
            output_text='答案：x=2\n{"version":"1","kind":"linear","payload":{"equation":"2x+3=7","x_exact":"2"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_sequence_odds_ok",
            prompt="连续的6个奇数的和等于60，这6个奇数是那6个",
            output_text='答案：5,7,9,11,13,15\n{"version":"1","kind":"sequence","payload":{"n":6,"total":60,"parity":"odd","values":[5,7,9,11,13,15],"reason":"ok"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_system2x2_ok",
            prompt="解方程组：2x+3y=7; x-y=1",
            output_text='答案：x=2, y=1\n{"version":"1","kind":"system2x2","payload":{"a11":"2","a12":"3","b1":"7","a21":"1","a22":"-1","b2":"1","x_exact":"2","y_exact":"1"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_quadratic_ok",
            prompt="解方程：x^2-5x+6=0",
            output_text='答案：2,3\n{"version":"1","kind":"quadratic","payload":{"equation":"x^2-5x+6=0","a":"1","b":"-5","c":"6","roots":["3","2"]}}',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_progression_ok",
            prompt="等差数列 首项=2 公差=3 求第5项",
            output_text='答案：14\n{"version":"1","kind":"progression","payload":{"kind":"arithmetic","a1":"2","n":5,"param":"3","query":"an","result":"14"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
        RegressionCase(
            name="math_neighbors_ok",
            prompt="中间数字是33，左右上下的数字是多少就可以组成与33连续的数字",
            output_text='答案：上=31, 左=32, 右=34, 下=35\n{"version":"1","kind":"neighbors","payload":{"center":33,"up":31,"left":32,"right":34,"down":35,"reason":"ok"}}\n',
            history_texts=[],
            expect_hard_ok=True,
        ),
    ]


def run_regression_suite(suite: VerifierSuite | None = None) -> RegressionReport:
    s = suite or VerifierSuite()
    cases = default_regression_cases()
    rows: list[dict[str, Any]] = []
    passed = 0
    for c in cases:
        if not isinstance(c.prompt, str) or not isinstance(c.output_text, str):
            raise ValidationError("invalid regression case")
        ver = s.verify_all(
            prompt=c.prompt,
            output_text=c.output_text,
            metadata={"history_texts": c.history_texts},
        )
        hard_ok = bool(ver.get("hard_ok", False))
        ok = hard_ok == bool(c.expect_hard_ok)
        if ok:
            passed += 1
        rows.append({"name": c.name, "expect_hard_ok": c.expect_hard_ok, "hard_ok": hard_ok, "ver": ver})
    total = len(cases)
    return RegressionReport(
        ts_ms=int(time.time() * 1000),
        total=total,
        passed=passed,
        failed=total - passed,
        cases=rows,
    )
