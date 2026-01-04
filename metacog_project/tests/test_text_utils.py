from __future__ import annotations

import unittest

from metacog.util.text import (
    normalize_whitespace,
    truncate_end,
    truncate_middle,
    estimate_tokens,
    bounded_join,
    JoinBudget,
    safe_split_lines,
)
from metacog.errors import BudgetExceededError, ValidationError


class TestTextUtils(unittest.TestCase):
    def test_normalize_whitespace(self) -> None:
        s = "a   b\t\tc\n  d   e"
        out = normalize_whitespace(s)
        self.assertEqual(out.splitlines()[0], "a b c")

    def test_normalize_whitespace_no_newlines(self) -> None:
        s = "a   b\t\tc\n  d   e"
        out = normalize_whitespace(s, preserve_newlines=False)
        self.assertEqual(out, "a b c\n d e")

    def test_normalize_whitespace_validation(self) -> None:
        with self.assertRaises(ValidationError):
            normalize_whitespace(123)  # type: ignore[arg-type]

    def test_truncate_end(self) -> None:
        self.assertEqual(truncate_end("abc", max_chars=10), "abc")
        self.assertTrue(truncate_end("x" * 50, max_chars=10).endswith("…"))

    def test_truncate_end_suffix_longer_than_max_chars(self) -> None:
        self.assertEqual(truncate_end("abcdefgh", max_chars=1, suffix="…"), "…")
        self.assertEqual(truncate_end("abcdefgh", max_chars=2, suffix="…"), "a…")

    def test_truncate_end_validation(self) -> None:
        with self.assertRaises(ValidationError):
            truncate_end(123, max_chars=1)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            truncate_end("x", max_chars=0)

    def test_truncate_middle(self) -> None:
        out = truncate_middle("0123456789", max_chars=6, marker="…")
        self.assertEqual(len(out), 6)
        self.assertIn("…", out)

    def test_truncate_middle_no_truncation(self) -> None:
        self.assertEqual(truncate_middle("abc", max_chars=10, marker="…"), "abc")

    def test_truncate_middle_marker_edge_cases(self) -> None:
        self.assertEqual(truncate_middle("0123456789", max_chars=1, marker="…"), "…")
        self.assertEqual(truncate_middle("0123456789", max_chars=2, marker="…"), "…")

    def test_truncate_middle_validation(self) -> None:
        with self.assertRaises(ValidationError):
            truncate_middle(123, max_chars=1)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            truncate_middle("x", max_chars=0)

    def test_estimate_tokens(self) -> None:
        self.assertGreaterEqual(estimate_tokens("hello world"), 1)
        self.assertEqual(estimate_tokens("中文"), 2)

    def test_estimate_tokens_validation(self) -> None:
        with self.assertRaises(ValidationError):
            estimate_tokens(123)  # type: ignore[arg-type]

    def test_bounded_join(self) -> None:
        b = JoinBudget(max_items=3, max_chars=5, separator="|")
        out = bounded_join(["aa", "bb", "cc"], budget=b)
        self.assertIn(out, ("aa", "aa|bb"))

    def test_bounded_join_validation(self) -> None:
        with self.assertRaises(ValidationError):
            bounded_join(["a"], budget=JoinBudget(max_items=0, max_chars=1))
        with self.assertRaises(ValidationError):
            bounded_join(["a"], budget=JoinBudget(max_items=1, max_chars=0))
        with self.assertRaises(ValidationError):
            bounded_join(["a"], budget=JoinBudget(max_items=1, max_chars=1, separator=1))  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            bounded_join([123], budget=JoinBudget(max_items=1, max_chars=1))  # type: ignore[list-item]

    def test_safe_split_lines_ok(self) -> None:
        s = "a\nb\nc"
        out = safe_split_lines(s, max_lines=3, max_chars=10)
        self.assertEqual(out, ["a", "b", "c"])

    def test_safe_split_lines_exceeds_limits(self) -> None:
        with self.assertRaises(BudgetExceededError):
            safe_split_lines("x" * 20, max_lines=10, max_chars=5)
        with self.assertRaises(BudgetExceededError):
            safe_split_lines("a\nb\nc", max_lines=2, max_chars=100)

    def test_safe_split_lines_validation(self) -> None:
        with self.assertRaises(ValidationError):
            safe_split_lines(123, max_lines=1, max_chars=1)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            safe_split_lines("x", max_lines=0, max_chars=10)
        with self.assertRaises(ValidationError):
            safe_split_lines("x", max_lines=10, max_chars=0)


if __name__ == "__main__":
    unittest.main()
