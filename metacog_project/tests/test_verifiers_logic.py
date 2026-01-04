from __future__ import annotations

import unittest

from metacog.evolution.verifiers import (
    IntraOutputConsistencyVerifier,
    ConstraintCoverageVerifier,
    CrossTurnConsistencyVerifier,
    MathAnswerVerifier,
    ProofCertificateVerifier,
)


class TestLogicVerifiers(unittest.TestCase):
    def test_intra_output_conflict(self) -> None:
        v = IntraOutputConsistencyVerifier()
        r = v.verify(prompt="x", output_text="必须启用审计日志。\n不要启用审计日志。\n", metadata={})
        self.assertFalse(r.ok)

    def test_constraint_coverage_requires_sections(self) -> None:
        v = ConstraintCoverageVerifier()
        r = v.verify(prompt="请包含安全与测试章节", output_text="## 安全\nok\n## 测试\nok", metadata={})
        self.assertTrue(r.ok)

    def test_cross_turn_flip(self) -> None:
        v = CrossTurnConsistencyVerifier()
        r = v.verify(
            prompt="continue",
            output_text="不要启用审计日志。",
            metadata={"history_texts": ["必须启用审计日志。"]},
        )
        self.assertFalse(r.ok)

    def test_math_answer(self) -> None:
        v = MathAnswerVerifier()
        r = v.verify(prompt="计算：2*(3+4)", output_text="答案：14", metadata={})
        self.assertTrue(r.ok)

    def test_proof_certificate(self) -> None:
        v = ProofCertificateVerifier()
        out = '答案：14\n{"version":"1","kind":"arithmetic","payload":{"expr":"2*(3+4)","exact":"14"}}\n'
        r = v.verify(prompt="计算：2*(3+4)", output_text=out, metadata={})
        self.assertTrue(r.ok)


if __name__ == "__main__":
    unittest.main()
