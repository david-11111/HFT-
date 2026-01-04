from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import ValidationError
from ..util.limits import require_text_within_limits
from .intent import Intent, IntentType


_QUESTION = re.compile(r"[?？]$")
_IMPERATIVE = re.compile(
    r"^(请|帮我|麻烦|给我|生成|写|实现|创建|设计|做一个|帮忙)\b", re.IGNORECASE
)
_INSTRUCTION = re.compile(r"(要求|必须|不要|需要|规范|输出|格式|限制)")


@dataclass(frozen=True, slots=True)
class ParsedIntent:
    intent: Intent
    rationale: str


class IntentParser:
    def __init__(self, *, max_text_chars: int, max_lines: int) -> None:
        self._max_text_chars = max_text_chars
        self._max_lines = max_lines

    def parse(self, text: str) -> ParsedIntent:
        require_text_within_limits(
            text, max_chars=self._max_text_chars, max_lines=self._max_lines, field="input"
        )
        t = text.strip()
        if not t:
            raise ValidationError("input text is empty")

        intent_type: IntentType = "unknown"
        confidence = 0.3
        rationale = "default/unknown"

        if _QUESTION.search(t):
            intent_type = "question"
            confidence = 0.7
            rationale = "endswith question mark"
        if _IMPERATIVE.search(t):
            intent_type = "request"
            confidence = max(confidence, 0.75)
            rationale = "imperative/request prefix"
        if _INSTRUCTION.search(t):
            intent_type = "instruction"
            confidence = max(confidence, 0.8)
            rationale = "contains constraint keywords"

        summary = t if len(t) <= 200 else t[:200] + "…"
        intent = Intent(intent_type=intent_type, summary=summary, confidence=confidence)
        intent.validate()
        return ParsedIntent(intent=intent, rationale=rationale)

