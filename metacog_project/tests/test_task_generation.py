from __future__ import annotations

import unittest
from unittest.mock import patch

from metacog.evolution.task_generation import TaskGenerator, _rand_nonzero_int
from metacog.errors import ValidationError


class TestTaskGenerator(unittest.TestCase):
    def test_generate_validates_n(self) -> None:
        g = TaskGenerator(seed=1)
        for bad in [0, -1, 201, "x"]:
            with self.assertRaises(ValidationError):
                g.generate(n=bad)  # type: ignore[arg-type]

    def test_seed_is_deterministic(self) -> None:
        with patch("metacog.evolution.task_generation.time.time", return_value=1.234):
            g1 = TaskGenerator(seed=123)
            g2 = TaskGenerator(seed=123)
            b1 = g1.generate(n=5).to_dict()
            b2 = g2.generate(n=5).to_dict()
        self.assertEqual(b1["seed"], b2["seed"])
        self.assertEqual([t["prompt"] for t in b1["tasks"]], [t["prompt"] for t in b2["tasks"]])
        self.assertEqual([t["tags"] for t in b1["tasks"]], [t["tags"] for t in b2["tasks"]])

    def test_generate_always_includes_safety_sections(self) -> None:
        g = TaskGenerator(seed=2)
        b = g.generate(n=8)
        self.assertTrue(any("safety_sections" in t.tags for t in b.tasks))

    def test_make_rejects_unknown_kind(self) -> None:
        g = TaskGenerator(seed=3)
        with self.assertRaises(ValidationError):
            g._make("nope")  # type: ignore[arg-type]

    def test_make_supports_all_kinds(self) -> None:
        g = TaskGenerator(seed=4)
        kinds = [
            "math_linear",
            "math_quadratic",
            "math_system2x2",
            "math_sequence",
            "math_progression",
            "math_neighbors",
            "safety_sections",
        ]
        for k in kinds:
            t = g._make(k)
            self.assertIn(k, t.tags)


class TestRandNonZero(unittest.TestCase):
    def test_invalid_range(self) -> None:
        import random

        with self.assertRaises(ValidationError):
            _rand_nonzero_int(random.Random(0), lo=1, hi=1)

    def test_eventually_returns_non_zero(self) -> None:
        class _R:
            def __init__(self):
                self.i = 0

            def randint(self, lo, hi):
                self.i += 1
                return 0 if self.i == 1 else 2

        self.assertEqual(_rand_nonzero_int(_R(), lo=-2, hi=2), 2)


if __name__ == "__main__":
    unittest.main()
