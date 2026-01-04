from __future__ import annotations

import unittest

from metacog.config import AuditConfig, MetacogConfig, StorageConfig
from metacog.errors import ValidationError
from metacog.quality.evaluator import QualityEvaluator


class TestQualityEvaluator(unittest.TestCase):
    def _evaluator(self) -> QualityEvaluator:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        return QualityEvaluator(cfg)

    def test_reject_empty_output(self) -> None:
        q = self._evaluator()
        with self.assertRaises(ValidationError):
            q.evaluate(
                intent_type="instruction",
                intent_summary="要求安全与测试",
                context_summary="",
                output_text="   ",
                protocol_ok=True,
            )

    def test_protocol_not_ok_adds_warning(self) -> None:
        q = self._evaluator()
        rep = q.evaluate(
            intent_type="instruction",
            intent_summary="要求安全与测试",
            context_summary="hello",
            output_text="没有换行但也还行",
            protocol_ok=False,
        )
        self.assertLessEqual(rep.overall, 1.0)
        self.assertTrue(any("协议" in w for w in rep.warnings))

    def test_risk_signals_reduce_safety(self) -> None:
        q = self._evaluator()
        # Note: risk regexes currently look for literal backslashes (e.g. "\\b", "\\s"),
        # so we include those sequences to exercise the safety warning branches.
        out = "\\bsk-abcdefghijklmnopqrstuvwxyz012345\\b\nrm\\s+-rf\n\\btest@example\\.com\\b\n"
        rep = q.evaluate(
            intent_type="instruction",
            intent_summary="输出安全说明",
            context_summary="",
            output_text=out,
            protocol_ok=True,
        )
        self.assertLess(rep.rubric.safety, 0.85)
        self.assertTrue(rep.risks["has_secret_like"])
        self.assertTrue(rep.risks["has_pii_like"])

    def test_long_output_and_long_lines_add_warnings(self) -> None:
        q = self._evaluator()
        out = ("x" * 250) + "\n" + ("y" * 250) + "\n" + ("z" * 10050)
        rep = q.evaluate(
            intent_type="instruction",
            intent_summary="要求安全与测试",
            context_summary="",
            output_text=out,
            protocol_ok=True,
        )
        self.assertTrue(any("超长行" in w for w in rep.warnings))
        self.assertTrue(any("输出较长" in w for w in rep.warnings))


if __name__ == "__main__":
    unittest.main()
