from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])([A-Za-z0-9._%+-]*)(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_PHONE = re.compile(r"\b(\d{3})[- ]?(\d{3,4})[- ]?(\d{4})\b")
_SECRET = re.compile(r"\b(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,})\b")


@dataclass(frozen=True, slots=True)
class RedactionConfig:
    redact_emails: bool = True
    redact_phones: bool = True
    redact_secrets: bool = True
    max_string: int = 4000


class Redactor:
    """Best-effort log redaction to reduce accidental sensitive data retention."""

    def __init__(self, config: RedactionConfig | None = None) -> None:
        self._cfg = config or RedactionConfig()

    def redact_str(self, s: str) -> str:
        if len(s) > self._cfg.max_string:
            s = s[: self._cfg.max_string] + "…"
        if self._cfg.redact_secrets:
            s = _SECRET.sub("[REDACTED_SECRET]", s)
        if self._cfg.redact_emails:
            s = _EMAIL.sub(lambda m: f"{m.group(1)}***{m.group(3)}", s)
        if self._cfg.redact_phones:
            s = _PHONE.sub(lambda m: f"{m.group(1)}-***-{m.group(3)}", s)
        return s

    def redact(self, obj: Any) -> Any:
        if obj is None:
            return None
        if isinstance(obj, (int, float, bool)):
            return obj
        if isinstance(obj, str):
            return self.redact_str(obj)
        if isinstance(obj, list):
            return [self.redact(x) for x in obj[:2000]]
        if isinstance(obj, dict):
            out: dict[str, Any] = {}
            for i, (k, v) in enumerate(obj.items()):
                if i >= 2000:
                    out["__truncated__"] = True
                    break
                out[str(k)[:200]] = self.redact(v)
            return out
        return self.redact_str(repr(obj))

