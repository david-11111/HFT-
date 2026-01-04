from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import re

from ..errors import ValidationError
from ..util.text import estimate_tokens, truncate_end


_NEG_WORDS = ("不要", "不得", "禁止", "never", "not", "no")
_ALLOW_WORDS = ("可以", "建议", "recommend", "you can")
_SAFETY = ("安全", "稳定", "检测", "校验", "边界", "超时", "预算", "审计", "脱敏")


@dataclass(frozen=True, slots=True)
class AlignmentResult:
    ok: bool
    score: float
    issues: list[str]
    missing: list[str]
    evidence: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "score": float(self.score),
            "issues": list(self.issues),
            "missing": list(self.missing),
            "evidence": dict(self.evidence),
        }


class IntentAlignmentChecker:
    """Ensure the processing result is aligned with intent constraints.

    This is heuristic and conservative:
    - If intent includes negative constraints, we check that output doesn't encourage prohibited actions.
    - If intent requires safety/stability, we check that output mentions at least some safety mechanisms.
    """

    def check(self, *, intent_text: str, output_text: str) -> AlignmentResult:
        if not isinstance(intent_text, str) or not isinstance(output_text, str):
            raise ValidationError("intent_text/output_text must be str")
        it = intent_text.strip()
        out = output_text.strip()
        issues: list[str] = []
        missing: list[str] = []

        if not out:
            return AlignmentResult(
                ok=False,
                score=0.0,
                issues=["输出为空。"],
                missing=[],
                evidence={"intent_preview": truncate_end(it, max_chars=140)},
            )

        score = 0.8

        # Contradiction: "不要/不得" in intent but "可以/建议" in output.
        if any(w in it for w in _NEG_WORDS) and any(w in out for w in _ALLOW_WORDS):
            issues.append("疑似违反否定约束：意图包含不要/不得，但输出包含可以/建议。")
            score -= 0.22

        # Safety expectations.
        if "安全" in it or "稳定" in it or "检测" in it:
            found = [w for w in _SAFETY if w in out]
            if len(found) < 2:
                missing.append("安全/稳定相关机制描述不足")
                score -= 0.18
                issues.append("意图强调安全/稳定，但输出相关机制提及较少。")

        # Very short output for instruction-like intents.
        if ("要求" in it or "必须" in it) and estimate_tokens(out) < 80:
            issues.append("意图约束较强但输出偏短，可能遗漏关键内容。")
            score -= 0.16

        # Presence of actionable artifacts for "code/project" intents.
        if any(k in it for k in ("代码", "项目", "接口", "模块", "测试")):
            if not (".py" in out or "python -m" in out or "tests" in out):
                missing.append("缺少可运行/可测试提示")
                score -= 0.1

        score = max(0.0, min(1.0, score))
        ok = score >= 0.65 and not any("违反" in s for s in issues)
        evidence = {
            "intent_preview": truncate_end(it, max_chars=160),
            "output_preview": truncate_end(out, max_chars=160),
        }
        return AlignmentResult(ok=ok, score=score, issues=issues, missing=missing, evidence=evidence)


def intent_type_from_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    t = text.strip()
    if not t:
        return "unknown"
    if t.endswith(("?", "？")):
        return "question"
    if "要求" in t or "必须" in t or "不要" in t:
        return "instruction"
    if re.match(r"^(请|帮我|写|实现|生成)", t):
        return "request"
    return "unknown"

