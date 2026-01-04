from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time

from ..config import MetacogConfig
from ..errors import ValidationError
from ..util.limits import require_text_within_limits
from ..util.text import bounded_join, JoinBudget, normalize_whitespace
from .metrics import detect_risks
from .performance import PerformanceSample
from .scorers import (
    AccuracyInputs,
    ConsistencyInputs,
    RelevanceInputs,
    TimelinessInputs,
    ConfidenceInputs,
    calculate_accuracy,
    calculate_consistency,
    calculate_relevance,
    calculate_timeliness,
    calculate_confidence,
    summarize_for_debug,
)


@dataclass(frozen=True, slots=True)
class QualityComponents:
    accuracy: float
    consistency: float
    relevance: float
    timeliness: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "accuracy": float(self.accuracy),
            "consistency": float(self.consistency),
            "relevance": float(self.relevance),
            "timeliness": float(self.timeliness),
        }


@dataclass(slots=True)
class QualityAssessmentReport:
    score: float
    confidence: float
    components: QualityComponents
    warnings: list[str]
    risks: dict[str, Any]
    performance: dict[str, Any] | None
    debug: dict[str, Any]


class QualityAssessor:
    """Full quality assessment for each processing result.

    Best-effort "optimal" design:
    - If expected_result exists -> compute accuracy via similarity.
    - If absent -> proxy accuracy based on uncertainty + structure.
    - Always computes consistency/relevance/timeliness and a calibrated confidence.
    - Safety signals reduce score and confidence.
    """

    def __init__(self, config: MetacogConfig) -> None:
        config.validate()
        self._cfg = config

    def assess_quality(
        self,
        *,
        processing_result: str,
        context: dict[str, Any],
        history: list[dict[str, Any]] | list[str],
        expected_result: str | None = None,
        processing_time_s: float | None = None,
        perf: PerformanceSample | None = None,
        alpha: float = 0.35,
        beta: float = 0.2,
        gamma: float = 0.3,
        delta: float = 0.15,
    ) -> QualityAssessmentReport:
        # Input bounds
        require_text_within_limits(
            processing_result,
            max_chars=self._cfg.safety.max_text_chars,
            max_lines=self._cfg.safety.max_lines,
            field="processing_result",
        )
        if expected_result is not None:
            require_text_within_limits(
                expected_result,
                max_chars=self._cfg.safety.max_text_chars,
                max_lines=self._cfg.safety.max_lines,
                field="expected_result",
            )
        if not isinstance(context, dict):
            raise ValidationError("context must be dict")
        if not isinstance(history, list):
            raise ValidationError("history must be list")
        for w in (alpha, beta, gamma, delta):
            if not isinstance(w, (float, int)):
                raise ValidationError("weights must be float")
        wsum = float(alpha) + float(beta) + float(gamma) + float(delta)
        if wsum <= 0:
            raise ValidationError("sum of weights must be > 0")

        ctx_text = self._context_text(context)
        hist_texts = self._history_texts(history)
        out = normalize_whitespace(processing_result)

        start = time.perf_counter()

        accuracy = calculate_accuracy(AccuracyInputs(result_text=out, expected_text=expected_result))
        consistency = calculate_consistency(
            ConsistencyInputs(result_text=out, history_texts=hist_texts[-20:])
        )
        relevance = calculate_relevance(RelevanceInputs(result_text=out, context_text=ctx_text))
        timeliness = calculate_timeliness(
            TimelinessInputs(
                processing_time_s=float(processing_time_s or 0.0),
                soft_timeout_s=float(self._cfg.safety.soft_timeout_s),
            )
        )

        risks = detect_risks(out)
        risk_dict = {
            "has_urls": risks.has_urls,
            "has_pii_like": risks.has_pii_like,
            "has_secret_like": risks.has_secret_like,
            "has_dangerous_commands": risks.has_dangerous_commands,
        }
        safety_penalty = self._safety_penalty(risk_dict)

        raw_score = (
            float(alpha) * accuracy
            + float(beta) * consistency
            + float(gamma) * relevance
            + float(delta) * timeliness
        ) / wsum
        score = max(0.0, min(1.0, raw_score - safety_penalty))

        confidence = calculate_confidence(
            ConfidenceInputs(
                quality_score=score,
                accuracy=accuracy,
                consistency=consistency,
                relevance=relevance,
                safety_penalty=safety_penalty * 1.1,
            )
        )

        warnings = self._warnings(
            score=score,
            accuracy=accuracy,
            consistency=consistency,
            relevance=relevance,
            timeliness=timeliness,
            risks=risk_dict,
            expected_present=(expected_result is not None),
        )

        elapsed_eval_ms = int((time.perf_counter() - start) * 1000)
        debug = {
            "eval_ms": elapsed_eval_ms,
            "context_len": len(ctx_text),
            "history_items": len(hist_texts),
            "result_preview": summarize_for_debug(out),
            "expected_present": expected_result is not None,
        }

        performance = perf.to_dict() if perf else None
        return QualityAssessmentReport(
            score=score,
            confidence=confidence,
            components=QualityComponents(
                accuracy=accuracy,
                consistency=consistency,
                relevance=relevance,
                timeliness=timeliness,
            ),
            warnings=warnings,
            risks=risk_dict,
            performance=performance,
            debug=debug,
        )

    def _context_text(self, context: dict[str, Any]) -> str:
        # Build a bounded context string for relevance computation.
        summary = context.get("summary", "")
        if not isinstance(summary, str):
            summary = ""
        msgs = context.get("messages", [])
        lines: list[str] = []
        if summary.strip():
            lines.append("SUMMARY: " + summary.strip())
        if isinstance(msgs, list):
            for m in msgs[-40:]:
                if not isinstance(m, dict):
                    continue
                role = m.get("role", "")
                txt = m.get("text", "")
                if isinstance(role, str) and isinstance(txt, str) and txt.strip():
                    lines.append(f"{role}: {txt.strip()}")
        return bounded_join(lines, budget=JoinBudget(max_items=60, max_chars=12_000))

    def _history_texts(self, history: list[dict[str, Any]] | list[str]) -> list[str]:
        out: list[str] = []
        for item in history[-50:]:
            if isinstance(item, str):
                if item.strip():
                    out.append(item)
            elif isinstance(item, dict):
                t = item.get("text") or item.get("payload", {}).get("text")  # type: ignore[union-attr]
                if isinstance(t, str) and t.strip():
                    out.append(t)
        # Bound total size to avoid evaluation overload.
        return out[-50:]

    def _safety_penalty(self, risks: dict[str, Any]) -> float:
        penalty = 0.0
        if risks.get("has_secret_like"):
            penalty += 0.22
        if risks.get("has_pii_like"):
            penalty += 0.08
        if risks.get("has_dangerous_commands"):
            penalty += 0.12
        return min(0.5, penalty)

    def _warnings(
        self,
        *,
        score: float,
        accuracy: float,
        consistency: float,
        relevance: float,
        timeliness: float,
        risks: dict[str, Any],
        expected_present: bool,
    ) -> list[str]:
        w: list[str] = []
        if not expected_present:
            w.append("未提供 expected_result：accuracy 使用代理指标（不等价于真实准确率）。")
        if score < 0.6:
            w.append("综合质量分偏低，建议先缩小任务范围并补充可验证输出。")
        if accuracy < 0.55:
            w.append("accuracy 偏低：建议增加明确结论、可验证步骤或对照标准答案。")
        if consistency < 0.55:
            w.append("consistency 偏低：与历史输出可能不一致，建议复核约束与前提。")
        if relevance < 0.45:
            w.append("relevance 偏低：与上下文关联度不足，建议重申关键约束/目标。")
        if timeliness < 0.45:
            w.append("timeliness 偏低：处理耗时接近/超过预算，建议减少单次负载或提高预算。")
        if risks.get("has_secret_like"):
            w.append("风险：疑似包含密钥/凭据模式，建议脱敏并避免写入日志。")
        if risks.get("has_pii_like"):
            w.append("风险：疑似包含个人信息模式，建议脱敏并遵循合规要求。")
        if risks.get("has_dangerous_commands"):
            w.append("风险：包含高风险命令模式，建议加二次确认/最小权限。")
        return w
