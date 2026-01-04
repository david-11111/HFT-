from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from ..errors import ValidationError


SectionPolicyName = Literal[
    "default",
    "code_delivery",
    "analysis_report",
]


_FENCE = re.compile(r"^```", re.M)
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S+", re.M)
_BULLET = re.compile(r"^\s*[-*]\s+\S+", re.M)
_NUMBERED = re.compile(r"^\s*\d+\.\s+\S+", re.M)


@dataclass(frozen=True, slots=True)
class StructureFindings:
    ok: bool
    warnings: list[str]
    required_missing: list[str]
    stats: dict


@dataclass(frozen=True, slots=True)
class OutputStructurePolicy:
    name: SectionPolicyName = "default"
    require_newlines: bool = True
    require_sections: tuple[str, ...] = ()
    require_code_fences_balanced: bool = True
    require_actionability: bool = False

    @staticmethod
    def for_intent(intent_type: str) -> "OutputStructurePolicy":
        # In instruction/request modes, enforce more actionable structure.
        if intent_type in ("instruction", "request"):
            return OutputStructurePolicy(
                name="code_delivery",
                require_newlines=True,
                require_sections=("使用方法", "安全", "测试"),
                require_code_fences_balanced=True,
                require_actionability=True,
            )
        return OutputStructurePolicy(name="default", require_newlines=True)


class OutputStructureChecker:
    """Structural checks for outputs (format/sections/actionability)."""

    def check(self, text: str, *, policy: OutputStructurePolicy) -> StructureFindings:
        if not isinstance(text, str):
            raise ValidationError("text must be str")
        if not isinstance(policy, OutputStructurePolicy):
            raise ValidationError("policy must be OutputStructurePolicy")

        warnings: list[str] = []
        required_missing: list[str] = []

        stripped = text.strip()
        if not stripped:
            return StructureFindings(ok=False, warnings=["输出为空。"], required_missing=[], stats={})

        if policy.require_newlines and "\n" not in stripped:
            warnings.append("输出缺少换行分段，建议结构化（标题/列表）。")

        # Code fence balance check.
        fence_count = len(_FENCE.findall(text))
        if policy.require_code_fences_balanced and (fence_count % 2 != 0):
            warnings.append("代码围栏 ``` 数量为奇数，疑似未闭合。")

        # Heuristic: does it have headings or lists?
        has_heading = bool(_HEADING.search(text))
        has_list = bool(_BULLET.search(text) or _NUMBERED.search(text))
        if not has_heading and not has_list and len(text) > 400:
            warnings.append("输出缺少标题/列表结构，阅读成本较高。")

        # Required sections (simple substring; multi-lingual projects can customize).
        for sec in policy.require_sections:
            if sec not in text:
                required_missing.append(sec)

        if policy.require_actionability:
            # Actionability: at least one runnable-looking command or file path reference.
            has_command = any(
                k in text
                for k in (
                    "python -m",
                    "pip ",
                    "python ",
                    "pytest",
                    "unittest",
                    "运行",
                    "命令",
                )
            )
            has_path_hint = any(
                s in text
                for s in (
                    ".py",
                    "README",
                    "tests/",
                    "src/",
                    "metacog/",
                )
            )
            if not (has_command or has_path_hint):
                warnings.append("输出可操作性不足：缺少运行/测试命令或文件路径提示。")

        ok = len(required_missing) == 0 and (len(warnings) == 0 or fence_count % 2 == 0)
        stats = {
            "fence_count": fence_count,
            "has_heading": has_heading,
            "has_list": has_list,
            "length": len(text),
        }
        return StructureFindings(ok=ok, warnings=warnings, required_missing=required_missing, stats=stats)


def infer_policy_from_intent(intent_type: str) -> OutputStructurePolicy:
    if not isinstance(intent_type, str):
        raise ValidationError("intent_type must be str")
    return OutputStructurePolicy.for_intent(intent_type)

