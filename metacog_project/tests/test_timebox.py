from __future__ import annotations

import unittest
from unittest.mock import patch

from metacog.errors import BudgetExceededError, ValidationError
from metacog.util.timebox import Deadline


class TestDeadline(unittest.TestCase):
    def test_from_timeout_validation(self) -> None:
        with self.assertRaises(ValidationError):
            Deadline.from_timeout("nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            Deadline.from_timeout(0)
        with self.assertRaises(ValidationError):
            Deadline.from_timeout(-1)

    def test_remaining_s_and_check(self) -> None:
        with patch("metacog.util.timebox.time.monotonic", return_value=100.0):
            d = Deadline.from_timeout(5.0)

        with patch("metacog.util.timebox.time.monotonic", return_value=104.0):
            self.assertAlmostEqual(d.remaining_s(), 1.0)
            d.check()

        with patch("metacog.util.timebox.time.monotonic", return_value=106.0):
            with self.assertRaises(BudgetExceededError) as ctx:
                d.check(hint="phase-x")
            self.assertIn("phase-x", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

