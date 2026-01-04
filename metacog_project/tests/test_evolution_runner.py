from __future__ import annotations

import unittest

from metacog.config import MetacogConfig
from metacog.quality.assessment import QualityAssessor
from metacog.evolution.runner import ExperimentRunner
from metacog.evolution.policies import StrategyBundle


class TestEvolutionRunner(unittest.TestCase):
    def test_runner_picks_winner(self) -> None:
        cfg = MetacogConfig()
        assessor = QualityAssessor(cfg)
        runner = ExperimentRunner(assessor)

        prompt = "请给出一个方案。要求安全、测试。"
        context = {"summary": "", "messages": []}
        history = []

        def gen(bundle: StrategyBundle) -> str:
            # Structured strategy tends to pass section verifier.
            if bundle.output == "structured_sections":
                return '## 安全\nok\n## 测试\npython -m unittest\nanswer\n{"version":"1","kind":"arithmetic","payload":{"expr":"2+2","exact":"4"}}'
            return "answer only"

        report = runner.run(prompt=prompt, context=context, history=history, generator=gen)
        self.assertIn("bundle", report.winner)


if __name__ == "__main__":
    unittest.main()
