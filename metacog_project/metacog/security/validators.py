from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import ValidationError, BudgetExceededError


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass(frozen=True, slots=True)
class TextPolicy:
    max_chars: int
    allow_control_chars: bool = False


def validate_text(text: str, policy: TextPolicy, *, field: str = "text") -> None:
    if not isinstance(text, str):
        raise ValidationError(f"{field} must be str")
    if len(text) > policy.max_chars:
        raise BudgetExceededError(f"{field} too long: {len(text)} > {policy.max_chars}")
    if not policy.allow_control_chars and _CONTROL.search(text):
        raise ValidationError(f"{field} contains control characters")


def validate_identifier(value: str, *, field: str, max_len: int = 64) -> None:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{field} must be non-empty str")
    if len(value) > max_len:
        raise ValidationError(f"{field} too long")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", value):
        raise ValidationError(f"{field} contains invalid characters")

