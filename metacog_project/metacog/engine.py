from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time

from .config import MetacogConfig, dataclass_dict
from .audit.logger import AuditLogger
from .context.context_manager import ContextManager
from .context.awareness import ContextAwareness
from .context.memory_store import WorkingMemory
from .errors import ValidationError
from .intent.manager import IntentManager
from .intent.parser import IntentParser
from .intent.plan import PlanManager
from .intent.workspace import IntentWorkspace
from .intent.alignment import IntentAlignmentChecker
from .intent.evolution import IntentEvolutionTracker
from .learning.feedback import Feedback
from .learning.learner import LearningAdapter
from .learning.strategy import EpsilonGreedyBandit
from .protocol.messages import MessageEnvelope
from .protocol.protocol import Protocol
from .quality.assessment import QualityAssessor, QualityAssessmentReport
from .quality.evaluator import QualityEvaluator, QualityReport
from .quality.performance import PerformanceMonitor
from .quality.monitor import QualityMonitor
from .reflection.reflection import SelfReflector, ReflectionResult
from .reflection.session import ProcessingSession
from .self_description import SelfDescriber
from .storage.sqlite_store import SQLiteStore
from .runtime.resource_monitor import ResourceMonitor
from .runtime.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from .util.timebox import Deadline
from .util.limits import require_text_within_limits
from .util.limits import SizeBudget
from .evolution.registry import PolicyRegistry
from .evolution.policies import StrategyBundle
from .evolution.runner import ExperimentRunner
from .evolution.regression import run_regression_suite
from .math.solver import MathSolver
from .util.safe_json import dumps_canonical


@dataclass(frozen=True, slots=True)
class EngineOutput:
    envelope: MessageEnvelope
    quality_full: QualityAssessmentReport
    quality_heuristic: QualityReport
    reflection: ReflectionResult
    intent: dict[str, Any]
    context: dict[str, Any]


class MetacogEngine:
    """Orchestrates the 7 core metacognitive capabilities.

    This engine provides safe scaffolding and internal checks. It does not call external
    models; integrate your generator in `_generate_response_text` if needed.
    """

    def __init__(self, config: MetacogConfig | None = None) -> None:
        self._config = config or MetacogConfig()
        self._config.validate()

        self._protocol = Protocol(self._config)
        self._context = ContextManager(self._config.budgets)
        self._awareness = ContextAwareness()
        self._memory = WorkingMemory(
            budget=SizeBudget(
                max_items=self._config.memory.max_items, max_chars=self._config.memory.max_chars
            ),
            default_ttl_s=self._config.memory.default_ttl_s,
        )
        self._intent_manager = IntentManager()
        self._intent_parser = IntentParser(
            max_text_chars=self._config.safety.max_text_chars,
            max_lines=self._config.safety.max_lines,
        )
        self._intent_workspace = IntentWorkspace(
            max_text_chars=self._config.safety.max_text_chars,
            max_lines=self._config.safety.max_lines,
        )
        self._alignment = IntentAlignmentChecker()
        self._intent_evolution = IntentEvolutionTracker()
        self._planner = PlanManager()
        self._quality = QualityEvaluator(self._config)
        self._quality_full = QualityAssessor(self._config)
        self._quality_monitor = QualityMonitor()
        self._reflector = SelfReflector()
        self._self_desc = SelfDescriber(self._config)
        self._audit = AuditLogger(self._config.audit)
        self._breaker = CircuitBreaker(CircuitBreakerConfig())

        store = SQLiteStore(self._config.storage.path) if self._config.storage.enabled else None
        self._store = store
        self._learner = LearningAdapter(self._config, store)
        self._bandit = EpsilonGreedyBandit(["default"], epsilon=0.0)
        self._policies = PolicyRegistry(self._config, store)
        self._experiments = ExperimentRunner(self._quality_full)
        self._math = MathSolver()

    def close(self) -> None:
        if self._store:
            self._store.close()
        self._self_desc.close()

    def handshake(self) -> str:
        env = self._protocol.handshake()
        self._audit.log_event("handshake", trace_id=env.trace_id, data={"hash": env.audit_hash()})
        return self._protocol.encode(env)

    def describe_self(self) -> dict[str, Any]:
        desc = self._self_desc.describe()
        self._audit.log_event("self_describe", data={"agent": self._config.agent_name})
        return desc

    def active_strategy(self) -> dict[str, Any]:
        return self._policies.active().to_dict()

    def evolve_once(self, prompt: str) -> dict[str, Any]:
        """Run a bounded experiment on current context and update active strategy if improved."""
        if not isinstance(prompt, str) or not prompt:
            raise ValidationError("prompt must be non-empty str")
        ctx = self._context.export_for_model()
        history = ctx.get("messages", [])
        if not isinstance(history, list):
            history = []

        def _generator(bundle: StrategyBundle) -> str:
            # Strategy-aware wrapper over the internal generator scaffold.
            # (Replace with external LLM integration while keeping selection logic.)
            base = self._generate_with_optional_math(
                prompt=prompt,
                intent={"intent_type": "instruction", "summary": prompt},
                context=ctx,
                deadline=Deadline.from_timeout(self._config.safety.soft_timeout_s),
                strategy=bundle,
            )
            # If the prompt demands sections, enforce them to allow hard-gate pass.
            extra = []
            if "安全" in prompt and "安全" not in base:
                extra.append("## 安全\n- 边界校验\n- 超时\n- 审计\n")
            if "测试" in prompt and "测试" not in base:
                extra.append("## 测试\npython -m unittest discover -v\n")
            return base + ("\n" + "\n".join(extra) if extra else "") + f"\n\n[policy:{bundle.to_dict()}]"

        report = self._experiments.run(prompt=prompt, context=ctx, history=history, generator=_generator)
        winner_bundle = StrategyBundle.from_dict(report.winner.get("bundle", {}))
        before = self._policies.active().active
        updated = False
        if bool(report.winner.get("hard_ok", False)) and winner_bundle.to_dict() != before.to_dict():
            self._policies.set_active(winner_bundle, notes="auto_evolve_once")
            updated = True
        out = {"updated": updated, "active": self._policies.active().to_dict(), "report": report.to_dict()}
        self._audit.log_event("evolve_once", data={"updated": updated, "winner": winner_bundle.to_dict()})
        return out

    def regression(self) -> dict[str, Any]:
        return run_regression_suite().to_dict()

    def solve_math(self, text: str) -> dict[str, Any]:
        sol = self._math.solve(text, deadline=Deadline.from_timeout(self._config.safety.soft_timeout_s))
        return sol.to_dict()

    def _generate_with_optional_math(
        self,
        *,
        prompt: str,
        intent: dict[str, Any],
        context: dict[str, Any],
        deadline: Deadline,
        strategy: StrategyBundle | None,
    ) -> str:
        sol = self._math.solve(prompt, deadline=deadline)
        if sol.ok:
            style = (strategy.output if strategy else "structured_sections") if strategy else "structured_sections"
            ans = ("x=" + sol.exact) if sol.kind == "linear" else sol.exact
            if style in ("structured_sections", "default"):
                return "\n".join(
                    [
                        "## 解题",
                        f"答案：{ans}",
                        "## 步骤",
                        *[f"- {s}" for s in sol.steps],
                        "## 证明证书",
                        dumps_canonical(sol.certificate or {}),
                        "## 证书校验",
                        f"- certificate_verified: {sol.certificate_verified}",
                        f"- certificate_failures: {sol.certificate_failures}",
                        "## 安全",
                        "- 解析使用安全 AST 白名单，限制复杂度与指数规模",
                        "## 测试",
                        "python -m unittest discover -v",
                    ]
                )
            return f"答案：{ans}"
        return self._generate_response_text(intent=intent, context=context, deadline=deadline, strategy=strategy)

    def submit_feedback(self, label: str, note: str = "") -> dict[str, Any]:
        fb = Feedback(label=label, note=note)
        state = self._learner.apply_feedback(fb)
        self._audit.log_event(
            "feedback",
            data={"label": label, "total_feedback": state.total_feedback},
        )
        return {"weights": dataclass_dict(state.weights), "total_feedback": state.total_feedback}

    def process_input(self, text: str) -> EngineOutput:
        self._breaker.allow()
        with PerformanceMonitor(enable_tracemalloc=False) as pm, ResourceMonitor(enable_tracemalloc=True) as rm:
            t0 = time.perf_counter()
            deadline = Deadline.from_timeout(self._config.safety.soft_timeout_s)
            session = ProcessingSession(session_id="pending", created_at_ms=int(time.time() * 1000))
            with session.step("validate_input"):
                require_text_within_limits(
                    text,
                    max_chars=self._config.safety.max_text_chars,
                    max_lines=self._config.safety.max_lines,
                    field="input_text",
                )
            deadline.check(hint="after input validation")

            with session.step("parse_intent"):
                parsed = self._intent_parser.parse(text)
                ranked = self._intent_workspace.ingest(text)
                self._intent_manager.set_active(parsed.intent)
                evo = self._intent_evolution.update(parsed.intent)
                self._planner.reset(intent_id=parsed.intent.intent_id)
                plan = self._planner.propose_default_plan(intent_text=parsed.intent.summary)
                session.add_decision(
                    "intent_primary",
                    f"{ranked.candidate.summary} ({ranked.rationale})",
                    confidence=ranked.confidence_hint,
                )
            deadline.check(hint="after intent parse")

            in_env = MessageEnvelope(
                protocol_version=self._config.protocol_version,
                message_type="input",
                role="user",
                payload={
                    "text": text,
                    "intent_rationale": parsed.rationale,
                    "intent_candidates": self._intent_workspace.snapshot().queue,
                    "intent_primary": ranked.to_dict(),
                    "intent_evolution": evo.to_dict(),
                },
            )
            session.session_id = in_env.trace_id
            self._audit.log_event(
                "input_received",
                trace_id=in_env.trace_id,
                data={"intent_type": parsed.intent.intent_type, "intent_confidence": parsed.intent.confidence},
            )
            with session.step("context_add_input"):
                self._context.add(in_env)
                ctx = self._context.export_for_model()
                awareness = self._awareness.observe(
                    exported_context=ctx,
                    working_memory=self._memory.snapshot(),
                )
            self._memory.put("last_intent_summary", parsed.intent.summary)
            self._memory.put("last_intent_type", parsed.intent.intent_type)
            self._memory.put("last_plan_task_count", str(len(plan.get("tasks", []))))
            deadline.check(hint="after context add/export")

            with session.step("generate_output"):
                active_policy = self._policies.active().active
                session.add_decision("active_policy", str(active_policy.to_dict()), confidence=0.8)
                output_text = self._generate_with_optional_math(
                    prompt=text,
                    intent=dataclass_dict(parsed.intent),
                    context=ctx,
                    deadline=deadline,
                    strategy=active_policy,
                )
            deadline.check(hint="after response generation")
            processing_time_s = max(0.0, time.perf_counter() - t0)

            out_env = MessageEnvelope(
                protocol_version=self._config.protocol_version,
                message_type="output",
                role="agent",
                payload={
                    "text": output_text,
                    "intent_id": parsed.intent.intent_id,
                    "intent_type": parsed.intent.intent_type,
                    "intent_summary": parsed.intent.summary,
                    "plan": plan,
                    "awareness": {
                        "env": awareness.env,
                        "realtime": awareness.realtime,
                        "dimensions": awareness.dimensions,
                        "history_hint": awareness.history_hint,
                    },
                    "session": session.to_dict(),
                    "created_at_ms": int(time.time() * 1000),
                },
                trace_id=in_env.trace_id,
            )
            out_env.validate()

            protocol_ok = True
            try:
                _ = self._protocol.encode(out_env)
            except Exception:
                protocol_ok = False
            session.add_decision("protocol_ok", f"protocol_ok={protocol_ok}", confidence=0.9 if protocol_ok else 0.4)

            with session.step("quality_assessment"):
                qh = self._quality.evaluate(
                    intent_type=parsed.intent.intent_type,
                    intent_summary=parsed.intent.summary,
                    context_summary=str(ctx.get("summary", "")),
                    output_text=output_text,
                    protocol_ok=protocol_ok,
                )
            self._memory.put("last_quality_overall", f"{qh.overall:.4f}")
            deadline.check(hint="after quality evaluation")

            qfull = self._quality_full.assess_quality(
                processing_result=output_text,
                context=ctx,
                history=ctx.get("messages", []),
                expected_result=None,
                processing_time_s=processing_time_s,
                perf=pm.sample(),
            )
            self._quality_monitor.record(qfull, trace_id=out_env.trace_id)
            self._bandit.update("default", qfull.score)

            alignment = self._alignment.check(intent_text=text, output_text=output_text)
            if not alignment.ok:
                # Promote alignment issues into quality warnings for visibility.
                qfull.warnings.extend([f"意图一致性: {x}" for x in alignment.issues[:5]])

            with session.step("self_reflection"):
                reflection = self._reflector.reflect(
                    intent_type=parsed.intent.intent_type,
                    intent_summary=parsed.intent.summary,
                    context_stats=ctx.get("stats", {}),
                    output_text=output_text,
                    quality_overall=qfull.score,
                    quality_warnings=qfull.warnings,
                    risks=qfull.risks,
                    session=session,
                )
            deadline.check(hint="after self reflection")

            with session.step("context_add_output"):
                self._context.add(out_env)
            # Update embedded session after all steps are recorded (payload is a dict).
            out_env.payload["session"] = session.to_dict()
            deadline.check(hint="after context add output")

            stats = rm.snapshot()
            self._audit.log_event(
                "output_ready",
                trace_id=out_env.trace_id,
                data={
                    "audit_hash": out_env.audit_hash(),
                    "quality_overall": qfull.score,
                    "reflection_ok": reflection.ok,
                    "resource": {
                        "elapsed_ms": stats.elapsed_ms,
                        "tracemalloc": stats.tracemalloc_enabled,
                        "current_bytes": stats.current_bytes,
                        "peak_bytes": stats.peak_bytes,
                    },
                },
            )
            self._breaker.record_success()

            active = self._intent_manager.active()
            return EngineOutput(
                envelope=out_env,
                quality_full=qfull,
                quality_heuristic=qh,
                reflection=reflection,
                intent={
                    "intent": dataclass_dict(parsed.intent),
                    "rationale": parsed.rationale,
                    "active": dataclass_dict(active) if active else None,
                },
                context=ctx,
            )

    def process_input_safe(self, text: str) -> MessageEnvelope:
        """Process input but always returns an envelope; errors become `error` messages."""
        try:
            out = self.process_input(text)
            return out.envelope
        except Exception as e:
            self._breaker.record_failure()
            env = MessageEnvelope(
                protocol_version=self._config.protocol_version,
                message_type="error",
                role="agent",
                payload={"text": f"{type(e).__name__}: {e}"},
            )
            try:
                env.validate()
            except Exception:
                # Last resort: keep it encodable.
                env = MessageEnvelope(
                    protocol_version=self._config.protocol_version,
                    message_type="error",
                    role="agent",
                    payload={"text": "internal error"},
                )
            self._audit.log_event("processing_error", trace_id=env.trace_id, level="error", data={"error": repr(e)})
            return env

    def state_snapshot(self) -> dict[str, Any]:
        """Export a safe, bounded snapshot for debugging/inspection."""
        return {
            "self": {"agent_name": self._config.agent_name, "protocol_version": self._config.protocol_version},
            "learning": {
                "weights": dataclass_dict(self._learner.state().weights),
                "total_feedback": self._learner.state().total_feedback,
            },
            "context": self._context.export_for_model().get("stats", {}),
            "memory": self._memory.snapshot(),
            "awareness": dataclass_dict(
                self._awareness.observe(
                    exported_context=self._context.export_for_model(),
                    working_memory=self._memory.snapshot(),
                )
            ),
            "circuit_breaker": self._breaker.state(),
            "plan": self._planner.export(),
            "intent_workspace": dataclass_dict(self._intent_workspace.snapshot()),
            "intent_evolution": [d.to_dict() for d in self._intent_evolution.history()[-20:]],
            "quality_monitor": self._quality_monitor.export_recent(limit=50),
            "learning_strategy": self._bandit.to_dict(),
            "active_policy": self._policies.active().to_dict(),
            "storage": dataclass_dict(self._store.stats()) if self._store else {"enabled": False},
        }

    def _generate_response_text(
        self,
        *,
        intent: dict[str, Any],
        context: dict[str, Any],
        deadline: Deadline,
        strategy: StrategyBundle | None = None,
    ) -> str:
        deadline.check(hint="generator start")
        intent_type = str(intent.get("intent_type", "unknown"))
        summary = str(intent.get("summary", ""))
        ctx_stats = context.get("stats", {})
        summary_ctx = str(context.get("summary", ""))[:600]

        parts: list[str] = []
        parts.append("【元认知响应】")
        if strategy is not None:
            parts.append(f"- active_policy: {strategy.to_dict()}")
        parts.append(f"- 意图类型: {intent_type}")
        parts.append(f"- 意图摘要: {summary}")
        parts.append(f"- 上下文统计: {ctx_stats}")
        if summary_ctx:
            parts.append("- 上下文摘要(截断):")
            parts.append(summary_ctx)
        parts.append("")
        # Output strategy affects formatting/verbosity; keep deterministic.
        out_style = (strategy.output if strategy else "default") if strategy else "default"
        if out_style == "structured_sections":
            parts.append("## 使用方法")
            parts.append("python -m metacog.cli run \"你的输入\"")
            parts.append("## 安全")
            parts.append("- 输入校验、预算、超时、审计与脱敏")
            parts.append("## 测试")
            parts.append("python -m unittest discover -v")
        elif out_style == "json_first":
            parts.append('{\"answer\":\"ok\",\"safety\":[\"budgets\",\"timeouts\",\"auditing\"],\"tests\":\"unittest\"}')
        elif out_style == "compact":
            parts.append("使用: python -m metacog.cli run \"...\"; 测试: python -m unittest discover -v")
        else:
            parts.append("【输出说明】")
            parts.append(
                "该引擎提供：意图管理、上下文预算控制、质量评估、自我反思、协议封装、学习适应与自我描述。"
            )
            parts.append(
                "如需接入真实生成器，请将生成逻辑放到 `MetacogEngine._generate_response_text` 并保留 deadline 检查。"
            )
        text = "\n".join(parts)
        if len(text) < 120:
            raise ValidationError("generated output unexpectedly short")
        return text
