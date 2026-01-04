from __future__ import annotations

from dataclasses import dataclass
import re

from ..errors import ValidationError, BudgetExceededError


_WS = re.compile(r"[ \t]+")
_CJK = re.compile(r"[\u4e00-\u9fff]")


def normalize_whitespace(text: str, *, preserve_newlines: bool = True) -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    if preserve_newlines:
        lines = text.splitlines()
        return "\n".join(_WS.sub(" ", ln).strip() for ln in lines)
    return _WS.sub(" ", text).strip()


def truncate_end(text: str, *, max_chars: int, suffix: str = "…") -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    if not isinstance(max_chars, int) or max_chars <= 0:
        raise ValidationError("max_chars must be positive int")
    if len(text) <= max_chars:
        return text
    if max_chars <= len(suffix):
        return suffix[:max_chars]
    return text[: max_chars - len(suffix)] + suffix


def truncate_middle(text: str, *, max_chars: int, marker: str = "…") -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    if not isinstance(max_chars, int) or max_chars <= 0:
        raise ValidationError("max_chars must be positive int")
    if len(text) <= max_chars:
        return text
    if max_chars <= len(marker) + 2:
        return marker[:max_chars]
    head = (max_chars - len(marker)) // 2
    tail = max_chars - len(marker) - head
    return text[:head] + marker + text[-tail:]


def safe_split_lines(text: str, *, max_lines: int, max_chars: int) -> list[str]:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    if not isinstance(max_lines, int) or max_lines <= 0:
        raise ValidationError("max_lines must be positive int")
    if not isinstance(max_chars, int) or max_chars <= 0:
        raise ValidationError("max_chars must be positive int")
    if len(text) > max_chars:
        raise BudgetExceededError("text exceeds max_chars")
    lines = text.splitlines()
    if len(lines) > max_lines:
        raise BudgetExceededError("text exceeds max_lines")
    return lines


def estimate_tokens(text: str) -> int:
    """Rough token estimate without external tokenizers.

    - CJK characters count as 1 token each (approx).
    - Non-CJK uses ~4 chars/token heuristic.
    """
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    cjk = len(_CJK.findall(text))
    non = max(0, len(text) - cjk)
    return cjk + (non + 3) // 4


@dataclass(frozen=True, slots=True)
class JoinBudget:
    max_items: int
    max_chars: int
    separator: str = "\n"

    def validate(self) -> None:
        if not isinstance(self.max_items, int) or self.max_items <= 0:
            raise ValidationError("max_items must be positive int")
        if not isinstance(self.max_chars, int) or self.max_chars <= 0:
            raise ValidationError("max_chars must be positive int")
        if not isinstance(self.separator, str):
            raise ValidationError("separator must be str")


def bounded_join(items: list[str], *, budget: JoinBudget) -> str:
    budget.validate()
    if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
        raise ValidationError("items must be list[str]")
    out: list[str] = []
    total = 0
    for i, s in enumerate(items[: budget.max_items]):
        extra = len(s) + (len(budget.separator) if out else 0)
        if total + extra > budget.max_chars:
            break
        out.append(s)
        total += extra
    return budget.separator.join(out)

