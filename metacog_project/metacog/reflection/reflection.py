from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..errors import ValidationError
from .diagnostics import Diagnostics
from .session import ProcessingSession


@dataclass(frozen=True, slots=True)
class ReflectionResult:
    ok: bool
    issues: list[str]
    suggestions: list[str]
    metadata: dict[str, Any]


class SelfReflector:
    """Self-reflection engine that checks consistency and proposes actions."""

    def __init__(self) -> None:
        self._diag = Diagnostics()

    def self_reflect(self, processing_session: ProcessingSession) -> dict[str, Any]:
        """Full self-reflection as a structured dict (matches the requested algorithm shape)."""
        if not isinstance(processing_session, ProcessingSession):
            raise ValidationError("processing_session must be ProcessingSession")

        process_reflection = self._reflect_on_process(processing_session.steps)
        decision_reflection = self._reflect_on_decisions(processing_session.decisions)
        error_reflection = self._reflect_on_errors(processing_session.errors)
        improvements = self._generate_improvements(process_reflection, decision_reflection, error_reflection)
        lessons = self._extract_lessons(processing_session, improvements)

        return {
            "insights": [process_reflection, decision_reflection, error_reflection],
            "improvements": improvements,
            "learned_lessons": lessons,
        }

    def reflect(
        self,
        *,
        intent_type: str,
        intent_summary: str,
        context_stats: dict[str, Any],
        output_text: str,
        quality_overall: float,
        quality_warnings: list[str],
        risks: dict[str, Any] | None = None,
        session: ProcessingSession | None = None,
    ) -> ReflectionResult:
        if not isinstance(output_text, str):
            raise ValidationError("output_text must be str")
        if not isinstance(quality_overall, (float, int)):
            raise ValidationError("quality_overall must be float")
        q = float(quality_overall)

        meta = {
            "intent_type": intent_type,
            "quality": q,
            "context_stats": dict(context_stats),
        }
        issues: list[str] = []
        suggestions: list[str] = []

        if q < 0.65:
            issues.append("整体质量评分偏低。")
            suggestions.append("先按“结构化输出 + 风险优先”重写一版，再复核。")

        if intent_type in ("instruction", "request") and len(output_text) < 80:
            issues.append("输出可能过短，疑似未满足指令型意图。")
            suggestions.append("补齐：范围、接口、边界条件、测试与运行方式。")

        if context_stats.get("summarized") and context_stats.get("total_chars", 0) > 0:
            issues.append("上下文已触发摘要，可能丢失细节。")
            suggestions.append("对关键约束进行显式重申（版本/限制/单位/边界）。")

        lower = output_text.lower()
        if "不要" in intent_summary and ("可以" in output_text or "建议" in output_text):
            issues.append("可能存在与“不要”约束相冲突的建议。")
            suggestions.append("重新对照约束，删除冲突内容或加条件限制。")

        for w in quality_warnings:
            if w not in issues:
                issues.append(w)

        if risks:
            for issue in self._diag.scan_risks(risks=risks):
                issues.append(issue.message)
                if issue.severity in ("warn", "error"):
                    suggestions.append("对敏感/高风险内容进行脱敏、加二次确认、或删除不必要指令。")

        for issue in self._diag.scan_contradictions(intent_summary=intent_summary, output_text=output_text):
            issues.append(issue.message)
            if issue.code == "intent_contradiction":
                suggestions.append("重新对照意图约束，删减冲突建议或增加前置条件。")

        if session is not None:
            try:
                full = self.self_reflect(session)
                meta["session_reflection"] = full
                if session.errors:
                    issues.append("处理会话包含错误记录，建议查看 session_reflection 并修正根因。")
            except Exception as e:
                issues.append(f"自我反思(session)失败: {type(e).__name__}")

        ok = len(issues) == 0 or q >= 0.8
        return ReflectionResult(ok=ok, issues=issues, suggestions=suggestions, metadata=meta)

    def _reflect_on_process(self, steps: list[Any]) -> dict[str, Any]:
        total = 0
        slow = []
        failed = 0
        for s in steps[-120:]:
            name = getattr(s, "name", "unknown")
            ok = bool(getattr(s, "ok", True))
            dur = int(getattr(s, "duration_ms", lambda: 0)())
            total += max(0, dur)
            if not ok:
                failed += 1
            if dur >= 250:
                slow.append({"step": str(name), "duration_ms": dur})
        insight = {
            "type": "process_reflection",
            "total_step_ms": total,
            "failed_steps": failed,
            "slow_steps": slow[:8],
            "notes": "steps are bounded and measured in ms",
        }
        return insight

    def _reflect_on_decisions(self, decisions: list[Any]) -> dict[str, Any]:
        low_conf = []
        for d in decisions[-120:]:
            conf = float(getattr(d, "confidence", 0.0))
            if conf < 0.55:
                low_conf.append({"decision": getattr(d, "name", "unknown"), "confidence": conf})
        return {
            "type": "decision_reflection",
            "decision_count": len(decisions),
            "low_confidence": low_conf[:10],
            "notes": "confidence is self-estimated; integrate ground-truth when available",
        }

    def _reflect_on_errors(self, errors: list[Any]) -> dict[str, Any]:
        by_type: dict[str, int] = {}
        samples = []
        for e in errors[-80:]:
            et = str(getattr(e, "error_type", "Error"))
            by_type[et] = by_type.get(et, 0) + 1
            if len(samples) < 5:
                samples.append(
                    {
                        "step": getattr(e, "step", "unknown"),
                        "error_type": et,
                        "message": getattr(e, "message", ""),
                    }
                )
        return {
            "type": "error_reflection",
            "error_count": len(errors),
            "error_types": by_type,
            "samples": samples,
        }

    def _generate_improvements(
        self, process_reflection: dict[str, Any], decision_reflection: dict[str, Any], error_reflection: dict[str, Any]
    ) -> list[dict[str, Any]]:
        improvements: list[dict[str, Any]] = []
        if int(process_reflection.get("failed_steps", 0)) > 0:
            improvements.append(
                {"action": "add_guardrails", "detail": "对失败步骤增加输入校验、超时与降级路径。"}
            )
        slow_steps = process_reflection.get("slow_steps", [])
        if isinstance(slow_steps, list) and slow_steps:
            improvements.append(
                {"action": "optimize_hotspots", "detail": "对慢步骤进行缓存/剪枝/预算收缩，避免雪崩。"}
            )
        if int(error_reflection.get("error_count", 0)) > 0:
            improvements.append(
                {"action": "root_cause_fix", "detail": "优先修复高频错误类型，并补充单元测试覆盖。"}
            )
        low_conf = decision_reflection.get("low_confidence", [])
        if isinstance(low_conf, list) and low_conf:
            improvements.append(
                {"action": "reduce_uncertainty", "detail": "对低置信度决策增加证据收集或请求更多约束。"}
            )
        if not improvements:
            improvements.append({"action": "maintain", "detail": "无明显问题，保持当前策略并继续监控。"})
        return improvements

    def _extract_lessons(self, session: ProcessingSession, improvements: list[dict[str, Any]]) -> list[str]:
        lessons: list[str] = []
        if session.errors:
            lessons.append("出现异常时应优先保证可恢复性：错误封装、降级与审计。")
        if any(i.get("action") == "optimize_hotspots" for i in improvements):
            lessons.append("性能瓶颈应在预算框架内优化：避免无界循环与过大上下文。")
        if any(i.get("action") == "reduce_uncertainty" for i in improvements):
            lessons.append("低置信度输出应转为可验证路径：提供测试/检查点/假设列表。")
        if not lessons:
            lessons.append("保持输出结构化与可审计，有助于持续提升质量。")
        return lessons
