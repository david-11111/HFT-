from __future__ import annotations

import unittest

from metacog.learning.feedback import Feedback
from metacog.errors import ValidationError


class TestFeedback(unittest.TestCase):
    def test_validate_ok(self) -> None:
        Feedback(label="good", note="ok", created_at_ms=1).validate()

    def test_validate_rejects_invalid_label(self) -> None:
        with self.assertRaises(ValidationError):
            Feedback(label="great", note="x", created_at_ms=1).validate()  # type: ignore[arg-type]

    def test_validate_rejects_non_str_note(self) -> None:
        with self.assertRaises(ValidationError):
            Feedback(label="good", note=123, created_at_ms=1).validate()  # type: ignore[arg-type]

    def test_validate_rejects_too_long_note(self) -> None:
        with self.assertRaises(ValidationError):
            Feedback(label="good", note="x" * 4001, created_at_ms=1).validate()

    def test_validate_rejects_non_positive_created_at(self) -> None:
        with self.assertRaises(ValidationError):
            Feedback(label="good", note="", created_at_ms=0).validate()
        with self.assertRaises(ValidationError):
            Feedback(label="good", note="", created_at_ms=-1).validate()


if __name__ == "__main__":
    unittest.main()

