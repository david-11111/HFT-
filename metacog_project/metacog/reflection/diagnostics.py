from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import re

from ..errors import ValidationError


_MUST = re.compile(r"\b必须\b")
_MUST_NOT = re.compile(r"\b(禁止|不得|不要|不可)\b")
_ABSOLUTES = re.compile(r"\b(永远|一定|绝对)\b")


@dataclass(frozen=True, slots=True)
class DiagnosticIssue:
    code: str
    message: str
    severity: str  # info|warn|error
    evidence: dict[str, Any]


class Diagnostics:
    """Rule-based diagnostics to assist self-reflection."""

    def scan_contradictions(self, *, intent_summary: str, output_text: str) -> list[DiagnosticIssue]:
        if not isinstance(intent_summary, str) or not isinstance(output_text, str):
            raise ValidationError("intent_summary/output_text must be str")
        issues: list[DiagnosticIssue] = []

        # Very coarse contradiction heuristic: "不得/不要" in intent but "可以/建议" in output.
        if _MUST_NOT.search(intent_summary) and ("可以" in output_text or "建议" in output_text):
            issues.append(
                DiagnosticIssue(
                    code="intent_contradiction",
                    message="输出可能与否定约束冲突（不要/不得 vs 可以/建议）。",
                    severity="warn",
                    evidence={"intent": intent_summary[:200], "signal": "可以/建议"},
                )
            )

        # Absolutes in output can be risky if not justified.
        if _ABSOLUTES.search(output_text):
            issues.append(
                DiagnosticIssue(
                    code="absolute_language",
                    message="输出包含绝对化表述（永远/一定/绝对），建议补充条件或依据。",
                    severity="info",
                    evidence={"signal": "absolute"},
                )
            )

        # Too many MUST without tests/validation mention.
        if _MUST.search(output_text) and ("测试" not in output_text and "验证" not in output_text):
            issues.append(
                DiagnosticIssue(
                    code="must_without_validation",
                    message="输出包含“必须”但未提及测试/验证，建议补充验证策略。",
                    severity="info",
                    evidence={"signal": "必须"},
                )
            )

        return issues

    def scan_risks(self, *, risks: dict[str, Any]) -> list[DiagnosticIssue]:
        if not isinstance(risks, dict):
            raise ValidationError("risks must be dict")
        issues: list[DiagnosticIssue] = []
        if risks.get("has_secret_like"):
            issues.append(
                DiagnosticIssue(
                    code="secret_like",
                    message="疑似包含密钥/凭据模式，应脱敏并避免记录。",
                    severity="error",
                    evidence={"has_secret_like": True},
                )
            )
        if risks.get("has_pii_like"):
            issues.append(
                DiagnosticIssue(
                    code="pii_like",
                    message="疑似包含个人信息模式，应脱敏并遵循合规要求。",
                    severity="warn",
                    evidence={"has_pii_like": True},
                )
            )
        if risks.get("has_dangerous_commands"):
            issues.append(
                DiagnosticIssue(
                    code="dangerous_commands",
                    message="输出包含高风险命令模式，应加二次确认/最小权限。",
                    severity="warn",
                    evidence={"has_dangerous_commands": True},
                )
            )
        return issues

