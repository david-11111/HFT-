from __future__ import annotations

import re
from dataclasses import dataclass


_URL = re.compile(r"https?://\\S+")
_EMAIL = re.compile(r"\\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}\\b")
_PHONE = re.compile(r"\\b\\d{3}[- ]?\\d{3,4}[- ]?\\d{4}\\b")
_DANGEROUS_SHELL = re.compile(r"\\b(rm\\s+-rf|del\\s+/s|format\\s+|shutdown\\s+/s)\\b", re.I)
_SECRETS = re.compile(r"\\b(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,})\\b")


@dataclass(frozen=True, slots=True)
class RiskSignals:
    has_urls: bool
    has_pii_like: bool
    has_secret_like: bool
    has_dangerous_commands: bool


def detect_risks(text: str) -> RiskSignals:
    return RiskSignals(
        has_urls=bool(_URL.search(text)),
        has_pii_like=bool(_EMAIL.search(text) or _PHONE.search(text)),
        has_secret_like=bool(_SECRETS.search(text)),
        has_dangerous_commands=bool(_DANGEROUS_SHELL.search(text)),
    )

