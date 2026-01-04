from __future__ import annotations

import unittest

from metacog.errors import BudgetExceededError, ValidationError
from metacog.security.validators import TextPolicy, validate_identifier, validate_text


class TestSecurityValidators(unittest.TestCase):
    def test_validate_text_too_long(self) -> None:
        policy = TextPolicy(max_chars=3)
        with self.assertRaises(BudgetExceededError):
            validate_text("abcd", policy)

    def test_validate_text_control_chars(self) -> None:
        policy = TextPolicy(max_chars=100, allow_control_chars=False)
        with self.assertRaises(ValidationError):
            validate_text("hi\x07", policy)

    def test_validate_identifier(self) -> None:
        validate_identifier("a_b-1.2:3", field="id")
        with self.assertRaises(ValidationError):
            validate_identifier("bad space", field="id")


if __name__ == "__main__":
    unittest.main()

