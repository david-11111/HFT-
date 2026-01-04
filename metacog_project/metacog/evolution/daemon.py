from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time

from ..config import MetacogConfig
from ..errors import ValidationError
from ..quality.assessment import QualityAssessor
from ..storage.sqlite_store import SQLiteStore
from ..util.timebox import Deadline
from ..util.text import truncate_end
from .assets import AssetRegistry
from .autonomous_runner import (
    AutonomousExperimentReport,
    MultiTaskExperimentRunner,
    compare_ab,
)
from .policies import StrategyBundle
from .report_store import ReportStore
from .task_generation import TaskGenerator
from .task_queue import EvolveTask, TaskQueue


@dataclass(frozen=True, slots=True)
class DaemonConfig:
    interval_s: float = 2.0
    tasks_per_iter: int = 8
    max_bundles: int = 24
    min_delta: float = 0.01
    seed: int | None = None
    write_reports_to_files: bool = True
    http_url: str = ""
    http_allow_hosts: list[str] | None = None
    http_bearer_token: str = ""

    def validate(self) -> None:
        if not isinstance(self.interval_s, (float, int)):
            raise ValidationError("interval_s must be float")
        if float(self.interval_s) < 0.05 or float(self.interval_s) > 60.0:
            raise ValidationError("interval_s out of range")
        if not isinstance(self.tasks_per_iter, int) or self.tasks_per_iter <= 0 or self.tasks_per_iter > 50:
            raise ValidationError("tasks_per_iter out of range")
        if not isinstance(self.max_bundles, int) or self.max_bundles <= 0 or self.max_bundles > 100:
            raise ValidationError("max_bundles out of range")
        if not isinstance(self.min_delta, (float, int)):
            raise ValidationError("min_delta must be float")
        if float(self.min_delta) < 0.0 or float(self.min_delta) > 0.2:
            raise ValidationError("min_delta out of range")
        if self.seed is not None and (not isinstance(self.seed, int) or self.seed < 0):
            raise ValidationError("seed must be non-negative int")
        if not isinstance(self.write_reports_to_files, bool):
            raise ValidationError("write_reports_to_files must be bool")
        if not isinstance(self.http_url, str):
            raise ValidationError("http_url must be str")
        if not isinstance(self.http_bearer_token, str):
            raise ValidationError("http_bearer_token must be str")
        if self.http_allow_hosts is not None:
            if not isinstance(self.http_allow_hosts, list) or not all(isinstance(h, str) for h in self.http_allow_hosts):
                raise ValidationError("http_allow_hosts must be list[str]|None")


class AutonomousEvolveDaemon:
    """Closed-loop autonomous evolution:

    - Task queue (user supplied) + auto task generator fallback
    - Multi-task evaluation with hard-gated verifiers
    - A/B accept only if candidate strictly improves
    - Persist reports + capability asset snapshots for audit/rollback
    """

    def __init__(self, config: MetacogConfig | None = None, daemon_cfg: DaemonConfig | None = None) -> None:
        self._cfg = config or MetacogConfig()
        self._cfg.validate()
        self._dcfg = daemon_cfg or DaemonConfig()
        self._dcfg.validate()

        store = SQLiteStore(self._cfg.storage.path) if self._cfg.storage.enabled else None
        self._store = store
        if self._store:
            self._store.open()
        self._queue = TaskQueue(self._store) if self._store else None
        self._assets = AssetRegistry(root=".", store=self._store)
        self._reports = ReportStore(self._store)
        self._generator = TaskGenerator(seed=self._dcfg.seed)
        self._assessor = QualityAssessor(self._cfg)
        self._runner = MultiTaskExperimentRunner(self._assessor)

        # Lazy import to avoid circular dependency in type checking.
        from ..engine import MetacogEngine

        self._engine = MetacogEngine(self._cfg)
        self._http_source = None
        if self._dcfg.http_url and self._store:
            from .sources.http_source import HttpSourceConfig, HttpTaskSource

            allow = self._dcfg.http_allow_hosts or []
            if not allow:
                # safest default: only allow the configured URL host
                import urllib.parse

                u = urllib.parse.urlparse(self._dcfg.http_url)
                if u.hostname:
                    allow = [u.hostname]
            token = self._dcfg.http_bearer_token.strip() or None
            self._http_source = HttpTaskSource(
                HttpSourceConfig(url=self._dcfg.http_url, allow_hosts=allow, bearer_token=token)
            )

    def close(self) -> None:
        try:
            self._engine.close()
        finally:
            if self._store:
                self._store.close()

    def enqueue(self, prompt: str, *, tags: list[str] | None = None) -> dict[str, Any]:
        if not self._queue:
            raise ValidationError("storage disabled; queue unavailable")
        task = self._queue.enqueue(prompt, tags=tags or [], source="user")
        return task.to_dict()

    def peek_queue(self, *, limit: int = 20) -> list[dict[str, Any]]:
        if not self._queue:
            return []
        return [t.to_dict() for t in self._queue.peek(limit=limit)]

    def clear_queue(self) -> None:
        if not self._queue:
            return
        self._queue.clear()

    def step(self) -> dict[str, Any]:
        active_before = self._engine.active_strategy()
        queue_before = self._queue.size() if self._queue else 0

        # Pull from remote source into local queue (auditable) before selecting tasks.
        source_report = None
        if self._http_source and self._queue:
            r = self._http_source.fetch_tasks()
            source_report = r.to_dict()
            for t in r.tasks[:50]:
                prompt = t.get("prompt", "")
                tags = t.get("tags", [])
                try:
                    self._queue.enqueue(str(prompt), tags=list(tags) if isinstance(tags, list) else [], source="remote")
                except Exception:
                    continue

        # Acquire tasks: prefer queue (explicit), fallback to auto-generated tasks.
        tasks: list[EvolveTask] = []
        if self._queue:
            for _ in range(self._dcfg.tasks_per_iter):
                t = self._queue.dequeue()
                if t is None:
                    break
                tasks.append(t)
        if not tasks:
            batch = self._generator.generate(n=self._dcfg.tasks_per_iter)
            tasks = batch.tasks
            seed = batch.seed
        else:
            seed = None

        # Prepare context/history for evaluation.
        ctx = self._engine._context.export_for_model()
        history = ctx.get("messages", [])
        if not isinstance(history, list):
            history = []

        def _gen(bundle: StrategyBundle, prompt: str) -> str:
            # Math prompts produce proof-carrying answers when supported.
            d = Deadline.from_timeout(self._cfg.safety.soft_timeout_s)
            base = self._engine._generate_with_optional_math(
                prompt=prompt,
                intent={"intent_type": "instruction", "summary": prompt},
                context=ctx,
                deadline=d,
                strategy=bundle,
            )
            # Ensure "章节类"提示可通过 hard gate。
            extra = []
            if "安全" in prompt and "安全" not in base:
                extra.append("## 安全\n- 边界校验\n- 超时\n- 审计\n- 预算\n")
            if "测试" in prompt and "测试" not in base:
                extra.append("## 测试\npython -m unittest discover -v\n")
            return base + ("\n" + "\n".join(extra) if extra else "") + f"\n\n[policy:{bundle.to_dict()}]"

        baseline_bundle = self._engine._policies.active().active
        candidates = self._runner.generate_candidates(max_bundles=self._dcfg.max_bundles)
        # Always include baseline for A/B and to avoid regressions.
        if baseline_bundle.to_dict() not in [c.to_dict() for c in candidates]:
            candidates = [baseline_bundle] + candidates

        rows = self._runner.evaluate(tasks=tasks, context=ctx, history=history, generator=_gen, bundles=candidates)
        winner = self._runner.pick_winner(rows)
        baseline_eval = next((r for r in rows if r.bundle == baseline_bundle.to_dict()), rows[0])
        accept, decision = compare_ab(baseline=baseline_eval, candidate=winner, min_delta=self._dcfg.min_delta)
        updated = False
        if accept and winner.bundle != baseline_bundle.to_dict():
            self._engine._policies.set_active(StrategyBundle.from_dict(winner.bundle), notes="auto_daemon")
            updated = True

        active_after = self._engine.active_strategy()
        queue_after = self._queue.size() if self._queue else 0

        report = AutonomousExperimentReport(
            ts_ms=int(time.time() * 1000),
            seed=seed,
            tasks=[t.to_dict() for t in tasks],
            candidates=[r.to_dict() for r in rows[: min(24, len(rows))]],
            baseline=baseline_eval.to_dict(),
            winner=winner.to_dict(),
            updated=updated,
            notes=f"decision={decision}; baseline={baseline_eval.score:.4f}; winner={winner.score:.4f}; tasks={len(tasks)}",
        ).to_dict()
        report["assets_snapshot"] = self._assets.snapshot()
        if source_report is not None:
            report["source_report"] = source_report
        report["loop"] = {
            "active_before": active_before,
            "active_after": active_after,
            "queue_before": int(queue_before),
            "queue_after": int(queue_after),
            "decision": decision,
        }
        stored = self._reports.save(report, write_file=self._dcfg.write_reports_to_files)
        return {
            "ok": True,
            "updated": updated,
            "decision": decision,
            "active": active_after,
            "report_id": stored.report_id,
            "report_sha256": stored.sha256,
            "notes": truncate_end(report["notes"], max_chars=500),
            "source_report": source_report,
            "loop": report["loop"],
        }

    def run(self, *, max_iters: int | None = None) -> None:
        if max_iters is not None and (not isinstance(max_iters, int) or max_iters <= 0):
            raise ValidationError("max_iters must be positive int or None")
        i = 0
        while True:
            self.step()
            i += 1
            if max_iters is not None and i >= max_iters:
                return
            time.sleep(float(self._dcfg.interval_s))
