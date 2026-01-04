from __future__ import annotations

import math
import re
from collections import Counter

from ..errors import ValidationError


_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?\.])\s+|\n+")
_TOKEN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


class ExtractiveSummarizer:
    """A deterministic, dependency-free summarizer for budget reduction."""

    def summarize(self, text: str, *, target_chars: int) -> str:
        if not isinstance(text, str):
            raise ValidationError("text must be str")
        if not isinstance(target_chars, int) or target_chars <= 0:
            raise ValidationError("target_chars must be positive int")
        if len(text) <= target_chars:
            return text

        sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
        if not sentences:
            return text[:target_chars]

        tokens = _TOKEN.findall(text.lower())
        freq = Counter(tokens)

        scored: list[tuple[float, int, str]] = []
        for idx, sent in enumerate(sentences):
            toks = _TOKEN.findall(sent.lower())
            if not toks:
                score = 0.0
            else:
                raw = sum(freq.get(t, 0) for t in toks) / max(1, len(toks))
                penalty = 1.0 + 0.08 * math.log(1 + len(sent))
                score = raw / penalty
            scored.append((score, idx, sent))

        scored.sort(reverse=True)
        picked: list[tuple[int, str]] = []
        total = 0
        for _, idx, sent in scored:
            if total >= target_chars:
                break
            picked.append((idx, sent))
            total += len(sent) + 1

        picked.sort(key=lambda x: x[0])
        summary = "\n".join(s for _, s in picked)
        if len(summary) > target_chars:
            summary = summary[:target_chars]
        return summary

