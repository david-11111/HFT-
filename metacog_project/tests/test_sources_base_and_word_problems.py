from __future__ import annotations

import unittest

from metacog.evolution.sources.base import require_non_empty_str, validate_task_dict
from metacog.math.word_problems import ChineseCrossConsecutiveProblemSolver, ChineseSequenceProblemSolver
from metacog.errors import ValidationError


class TestSourcesBase(unittest.TestCase):
    def test_require_non_empty_str(self) -> None:
        self.assertEqual(require_non_empty_str("  x  ", field="f"), "x")
        with self.assertRaises(ValidationError):
            require_non_empty_str("", field="f")
        with self.assertRaises(ValidationError):
            require_non_empty_str(123, field="f")  # type: ignore[arg-type]

    def test_validate_task_dict(self) -> None:
        ok, reason = validate_task_dict({"prompt": "hi", "tags": ["a"]})
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")

        self.assertEqual(validate_task_dict("x"), (False, "not_dict"))  # type: ignore[arg-type]
        self.assertEqual(validate_task_dict({}), (False, "missing_prompt"))
        self.assertEqual(validate_task_dict({"prompt": "x" * 20001}), (False, "prompt_too_long"))
        self.assertEqual(validate_task_dict({"prompt": "hi", "tags": None}), (True, "ok"))
        self.assertEqual(validate_task_dict({"prompt": "hi", "tags": "nope"}), (False, "bad_tags"))
        self.assertEqual(validate_task_dict({"prompt": "hi", "tags": [1]}), (False, "bad_tags"))  # type: ignore[list-item]
        self.assertEqual(validate_task_dict({"prompt": "hi", "tags": ["t"] * 33}), (False, "too_many_tags"))


class TestWordProblems(unittest.TestCase):
    def test_sequence_solver_none_when_not_matching(self) -> None:
        s = ChineseSequenceProblemSolver()
        self.assertIsNone(s.solve("hello"))
        with self.assertRaises(ValidationError):
            s.solve(123)  # type: ignore[arg-type]

    def test_sequence_solver_invalid_n(self) -> None:
        s = ChineseSequenceProblemSolver()
        sol = s.solve("连续的0个偶数的和为0")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertFalse(sol.ok)
        self.assertEqual(sol.reason, "invalid_n")

    def test_sequence_solver_non_integer_average(self) -> None:
        s = ChineseSequenceProblemSolver()
        sol = s.solve("连续的6个奇数的和等于61")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertFalse(sol.ok)
        self.assertEqual(sol.reason, "non_integer_average")

    def test_sequence_solver_parity_mismatch(self) -> None:
        s = ChineseSequenceProblemSolver()
        sol = s.solve("连续的2个奇数的和等于6")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertFalse(sol.ok)
        self.assertEqual(sol.reason, "parity_mismatch")

    def test_sequence_solver_chinese_numeral_ten(self) -> None:
        s = ChineseSequenceProblemSolver()
        sol = s.solve("连续的十个奇数的和等于100")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertTrue(sol.ok)
        self.assertEqual(sol.n, 10)
        self.assertEqual(sum(sol.values), 100)

    def test_cross_solver_branches(self) -> None:
        s = ChineseCrossConsecutiveProblemSolver()
        self.assertIsNone(s.solve("中间是33"))  # missing '连续' + layout cues
        sol = s.solve("中间33 左右 上下 连续")
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertEqual(sol.center, 33)
        with self.assertRaises(ValidationError):
            s.solve(123)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()

