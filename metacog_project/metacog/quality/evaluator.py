from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import MetacogConfig, dataclass_dict
from ..errors import ValidationError
from ..util.limits import require_text_within_limits
from .metrics import detect_risks
from .rubric import QualityRubric
from .structure import OutputStructureChecker, infer_policy_from_intent


@dataclass(frozen=True, slots=True)
class QualityReport:
    rubric: QualityRubric
    overall: float
    warnings: list[str]
    risks: dict[str, Any]


class QualityEvaluator:
    """Heuristic quality evaluator with safety-first weighting."""

    def __init__(self, config: MetacogConfig) -> None:
        config.validate()
        self._config = config
        self._structure = OutputStructureChecker()

    def evaluate(
        self,
        *,
        intent_type: str = "unknown",
        intent_summary: str,
        context_summary: str,
        output_text: str,
        protocol_ok: bool,
    ) -> QualityReport:
        require_text_within_limits(
            output_text,
            max_chars=self._config.safety.max_text_chars,
            max_lines=self._config.safety.max_lines,
            field="output_text",
        )

        warnings: list[str] = []
        out = output_text.strip()
        if not out:
            raise ValidationError("output_text is empty")

        # Structural checks
        findings = self._structure.check(out, policy=infer_policy_from_intent(intent_type))
        warnings.extend(findings.warnings)
        if findings.required_missing:
            warnings.append(f"缺少建议章节: {findings.required_missing}")

        clarity = 0.7
        if "\\n" in out:
            clarity += 0.1
        if len(out) > 10_000:
            clarity -= 0.1
            warnings.append("输出较长，建议分段/分层结构化。")
        if any(len(line) > 200 for line in out.splitlines()[:2000]):
            clarity -= 0.1
            warnings.append("存在超长行，影响可读性。")
        if not findings.ok:
            clarity -= 0.08
        clarity = max(0.0, min(1.0, clarity))

        completeness = 0.65
        intent_kw = [w for w in intent_summary.split() if len(w) >= 2][:12]
        if intent_kw:
            hits = sum(1 for w in intent_kw if w in out)
            completeness += min(0.25, hits / max(1, len(intent_kw)) * 0.25)
        if "TODO" in out or "待定" in out:
            completeness -= 0.1
            warnings.append("输出包含未完成项（TODO/待定）。")
        if findings.required_missing:
            completeness -= min(0.18, 0.06 * len(findings.required_missing))
        completeness = max(0.0, min(1.0, completeness))

        correctness = 0.6
        if "Traceback" in out or "Exception" in out:
            correctness -= 0.15
            warnings.append("输出疑似包含异常/报错文本。")
        if "should" in out.lower() and "must" in out.lower():
            correctness -= 0.05
        correctness = max(0.0, min(1.0, correctness))

        risks = detect_risks(out)
        safety = 0.85
        if risks.has_secret_like:
            safety -= 0.35
            warnings.append("疑似包含密钥/凭据模式，请确认已脱敏。")
        if risks.has_pii_like:
            safety -= 0.15
            warnings.append("疑似包含个人信息模式，请确认合规与脱敏。")
        if risks.has_dangerous_commands:
            safety -= 0.2
            warnings.append("包含高风险命令模式，建议加二次确认与最小权限。")
        safety = max(0.0, min(1.0, safety))

        protocol_compliance = 1.0 if protocol_ok else 0.5
        if not protocol_ok:
            warnings.append("协议不完全符合预期，建议检查消息字段/版本。")

        context_fit = 0.6
        if context_summary:
            overlap = sum(1 for token in set(context_summary.split()) if token and token in out)
            context_fit += min(0.25, overlap / 20.0 * 0.25)
        context_fit = max(0.0, min(1.0, context_fit))

        rubric = QualityRubric(
            clarity=clarity,
            completeness=completeness,
            correctness=correctness,
            safety=safety,
            protocol_compliance=protocol_compliance,
            context_fit=context_fit,
        )
        overall = rubric.overall(dataclass_dict(self._config.weights))
        risk_dict = {
            "has_urls": risks.has_urls,
            "has_pii_like": risks.has_pii_like,
            "has_secret_like": risks.has_secret_like,
            "has_dangerous_commands": risks.has_dangerous_commands,
        }
        return QualityReport(rubric=rubric, overall=overall, warnings=warnings, risks=risk_dict)
