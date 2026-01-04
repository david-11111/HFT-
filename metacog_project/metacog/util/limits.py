from __future__ import annotations

from dataclasses import dataclass
import re

from ..errors import ValidationError, BudgetExceededError


_LINE_SPLIT = re.compile(r"\r\n|\n|\r")


def require_text_within_limits(
    text: str,
    *,
    max_chars: int,
    max_lines: int,
    field: str = "text",
) -> None:
    if not isinstance(text, str):
        raise ValidationError(f"{field} must be str")
    if len(text) > max_chars:
        raise BudgetExceededError(f"{field} too long: {len(text)} > {max_chars}")
    lines = 1
    for _ in _LINE_SPLIT.finditer(text):
        lines += 1
        if lines > max_lines:
            raise BudgetExceededError(f"{field} too many lines: > {max_lines}")


@dataclass(frozen=True, slots=True)
class SizeBudget:
    max_items: int
    max_chars: int

    def validate(self) -> None:
        if not isinstance(self.max_items, int) or self.max_items <= 0:
            raise ValidationError("max_items must be positive int")
        if not isinstance(self.max_chars, int) or self.max_chars <= 0:
            raise ValidationError("max_chars must be positive int")

