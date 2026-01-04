from __future__ import annotations

import unittest

from metacog.evolution.policies import StrategyBundle, StrategyDecision
from metacog.evolution.sources.base import SourceFetchResult
from metacog.intent.alignment import IntentAlignmentChecker
from metacog.intent.alignment import intent_type_from_text
from metacog.math.solver import MathSolution, MathSolver
from metacog.math.word_problems import (
    ChineseCrossConsecutiveProblemSolver,
    ChineseSequenceProblemSolver,
    CrossConsecutiveSolution,
    SequenceSolution,
)
from metacog.selfdesc.benchmark import BenchmarkResult
from metacog.selfdesc.health import HealthSnapshot
from metacog.errors import ValidationError


class TestStrategyDecision(unittest.TestCase):
    def test_strategy_bundle_from_dict_validation(self) -> None:
        b = StrategyBundle.from_dict({"output": "compact", "context": "default", "planning": "minimal_plan"})
        self.assertEqual(b.output, "compact")
        with self.assertRaises(ValidationError):
            _ = StrategyBundle.from_dict("nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            StrategyBundle(output="bad").validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            StrategyBundle(context="bad").validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            StrategyBundle(planning="bad").validate()  # type: ignore[arg-type]

    def test_validate_ok(self) -> None:
        d = StrategyDecision(bundle=StrategyBundle(), rationale="ok", confidence=0.8)
        d.validate()

    def test_validate_rejects_long_rationale(self) -> None:
        d = StrategyDecision(bundle=StrategyBundle(), rationale="x" * 2001, confidence=0.8)
        with self.assertRaises(ValidationError):
            d.validate()

    def test_validate_rejects_confidence_out_of_range(self) -> None:
        for bad in [-0.1, 1.1]:
            d = StrategyDecision(bundle=StrategyBundle(), rationale="ok", confidence=bad)
            with self.assertRaises(ValidationError):
                d.validate()

    def test_validate_rejects_wrong_types(self) -> None:
        d = StrategyDecision(bundle=StrategyBundle(), rationale=123, confidence=0.8)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            d.validate()
        d2 = StrategyDecision(bundle=StrategyBundle(), rationale="ok", confidence="nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            d2.validate()


class TestSourceFetchResult(unittest.TestCase):
    def test_to_dict_bounds_notes_and_tasks(self) -> None:
        r = SourceFetchResult(
            ok=True,
            fetched=10,
            accepted=9,
            rejected=1,
            notes="n" * 1000,
            tasks=[{"prompt": str(i)} for i in range(300)],
        )
        d = r.to_dict()
        self.assertEqual(d["fetched"], 10)
        self.assertLessEqual(len(d["notes"]), 500)
        self.assertEqual(len(d["tasks"]), 200)


class TestAlignmentResult(unittest.TestCase):
    def test_empty_output_is_not_ok(self) -> None:
        c = IntentAlignmentChecker()
        r = c.check(intent_text="要求安全与测试", output_text="")
        self.assertFalse(r.ok)
        self.assertEqual(r.score, 0.0)
        self.assertIn("输出为空", r.issues[0])

    def test_negative_constraint_reduces_score(self) -> None:
        c = IntentAlignmentChecker()
        r = c.check(intent_text="不要启用审计。要求安全", output_text="可以启用审计。安全。")
        self.assertFalse(r.ok)
        self.assertGreaterEqual(r.score, 0.0)
        self.assertTrue(any("违反" in s for s in r.issues))

    def test_safety_intent_requires_more_mentions(self) -> None:
        c = IntentAlignmentChecker()
        r = c.check(intent_text="要求安全与稳定", output_text="这里有一个答案，但没提到机制。")
        self.assertFalse(r.ok)
        self.assertTrue(any("安全/稳定" in s for s in r.missing))

    def test_strong_constraints_with_short_output_is_flagged(self) -> None:
        c = IntentAlignmentChecker()
        r = c.check(intent_text="必须输出规范格式。要求测试。", output_text="ok")
        self.assertFalse(r.ok)
        self.assertTrue(any("输出偏短" in s for s in r.issues))

    def test_code_intent_requires_actionable_hints(self) -> None:
        c = IntentAlignmentChecker()
        r = c.check(intent_text="请给出测试方案", output_text="这里只是一些描述，没有命令。")
        self.assertTrue(any("可运行/可测试" in s for s in r.missing))
        self.assertLess(r.score, 0.8)


class TestIntentTypeFromText(unittest.TestCase):
    def test_validation(self) -> None:
        with self.assertRaises(ValidationError):
            intent_type_from_text(123)  # type: ignore[arg-type]

    def test_empty_is_unknown(self) -> None:
        self.assertEqual(intent_type_from_text(""), "unknown")

    def test_question(self) -> None:
        self.assertEqual(intent_type_from_text("why?"), "question")

    def test_instruction(self) -> None:
        self.assertEqual(intent_type_from_text("必须这样做"), "instruction")

    def test_request(self) -> None:
        self.assertEqual(intent_type_from_text("请写一个函数"), "request")


class TestMathAndWordProblemSolutions(unittest.TestCase):
    def test_math_solution_to_dict_contains_fields(self) -> None:
        sol = MathSolution(
            ok=True,
            kind="arithmetic",
            answer="4",
            exact="4",
            steps=["a"],
            error=None,
            certificate={"version": "1"},
            certificate_verified=True,
            certificate_failures=[],
        )
        d = sol.to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["kind"], "arithmetic")
        self.assertIsInstance(d["steps"], list)
        self.assertEqual(d["certificate"]["version"], "1")

    def test_sequence_solution_generation_and_serialization(self) -> None:
        s = ChineseSequenceProblemSolver()
        sol = s.solve("连续的6个奇数的和等于60")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertTrue(sol.ok)
        d = sol.to_dict()
        self.assertEqual(d["n"], 6)
        self.assertEqual(sum(d["values"]), 60)

    def test_cross_consecutive_solution_generation_and_serialization(self) -> None:
        s = ChineseCrossConsecutiveProblemSolver()
        sol = s.solve("中间数字是33，左右上下的数字是多少就可以组成与33连续的数字")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertTrue(sol.ok)
        d = sol.to_dict()
        self.assertEqual(d["center"], 33)
        self.assertEqual(d["up"], 31)
        self.assertEqual(d["down"], 35)

    def test_sequence_solution_to_dict_smoke(self) -> None:
        sol = SequenceSolution(ok=False, kind="consecutive_odds", n=0, total=0, values=[], reason="invalid_n")
        self.assertEqual(sol.to_dict()["reason"], "invalid_n")

    def test_cross_solution_to_dict_smoke(self) -> None:
        sol = CrossConsecutiveSolution(ok=True, center=10, up=8, left=9, right=11, down=12, reason="ok")
        self.assertEqual(sol.to_dict()["left"], 9)

    def test_math_solver_solution_serialization(self) -> None:
        solver = MathSolver()
        sol = solver.solve("2*(3+4)")
        self.assertTrue(sol.ok)
        d = sol.to_dict()
        self.assertEqual(d["exact"], "14")


class TestBenchmarkAndHealthSnapshots(unittest.TestCase):
    def test_benchmark_result_to_dict(self) -> None:
        r = BenchmarkResult(
            name="x",
            iterations=1,
            elapsed_s=0.1,
            ops_per_s=10.0,
            errors=0,
            timeouts=0,
        )
        d = r.to_dict()
        self.assertEqual(d["name"], "x")
        self.assertEqual(d["iterations"], 1)

    def test_health_snapshot_to_dict(self) -> None:
        s = HealthSnapshot(
            ts_ms=1,
            pid=2,
            thread_count=3,
            uptime_ms=4,
            tracemalloc_enabled=False,
            current_mem_bytes=0,
            peak_mem_bytes=0,
            open_files_hint=None,
        )
        d = s.to_dict()
        self.assertEqual(d["pid"], 2)
        self.assertIn("open_files_hint", d)


if __name__ == "__main__":
    unittest.main()
