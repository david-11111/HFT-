from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import re

from ..errors import ValidationError
from ..util.limits import require_text_within_limits
from ..util.text import normalize_whitespace, truncate_end


_SPLIT = re.compile(r"[。\n;；]+")
_PRIORITY = re.compile(r"\b(紧急|立刻|马上|优先|必须|强制|urgent|asap)\b", re.I)
_CONSTRAINT = re.compile(r"\b(要求|必须|不要|不得|限制|安全|稳定|规范|测试|性能)\b", re.I)
_DELIVERABLE = re.compile(r"\b(代码|项目|接口|模块|文档|测试|demo|cli|api)\b", re.I)


@dataclass(frozen=True, slots=True)
class ExtractedConstraints:
    keywords: list[str]
    priority_signal: float
    has_safety_constraints: bool
    deliverables: list[str]


@dataclass(frozen=True, slots=True)
class IntentCandidate:
    text: str
    summary: str
    constraints: ExtractedConstraints

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "summary": self.summary,
            "constraints": {
                "keywords": list(self.constraints.keywords),
                "priority_signal": self.constraints.priority_signal,
                "has_safety_constraints": self.constraints.has_safety_constraints,
                "deliverables": list(self.constraints.deliverables),
            },
        }


class IntentExtractor:
    """Extract multiple intent candidates + constraint signals from raw user input."""

    def __init__(self, *, max_text_chars: int, max_lines: int, max_candidates: int = 12) -> None:
        self._max_text_chars = max_text_chars
        self._max_lines = max_lines
        if not isinstance(max_candidates, int) or max_candidates <= 0 or max_candidates > 200:
            raise ValidationError("max_candidates out of range")
        self._max_candidates = max_candidates

    def split_candidates(self, text: str) -> list[str]:
        require_text_within_limits(
            text, max_chars=self._max_text_chars, max_lines=self._max_lines, field="input"
        )
        t = normalize_whitespace(text).strip()
        if not t:
            raise ValidationError("input text is empty")
        parts = [p.strip() for p in _SPLIT.split(t) if p.strip()]
        if not parts:
            return [t]
        # Limit to avoid pathological inputs.
        return parts[: self._max_candidates]

    def extract(self, text: str) -> list[IntentCandidate]:
        parts = self.split_candidates(text)
        out: list[IntentCandidate] = []
        for p in parts:
            c = self._constraints(p)
            summary = truncate_end(p, max_chars=200)
            out.append(IntentCandidate(text=p, summary=summary, constraints=c))
        return out

    def _constraints(self, text: str) -> ExtractedConstraints:
        kws = list(dict.fromkeys([m.group(0) for m in _CONSTRAINT.finditer(text)]))[:40]
        pr = 0.0
        if _PRIORITY.search(text):
            pr = 0.8
        elif "必须" in text or "要求" in text:
            pr = 0.6
        has_safety = any(k in ("安全", "稳定") for k in kws) or bool(re.search(r"\b(safe|secure)\b", text, re.I))
        delivs = list(dict.fromkeys([m.group(0) for m in _DELIVERABLE.finditer(text)]))[:40]
        return ExtractedConstraints(
            keywords=kws,
            priority_signal=float(pr),
            has_safety_constraints=bool(has_safety),
            deliverables=delivs,
        )

