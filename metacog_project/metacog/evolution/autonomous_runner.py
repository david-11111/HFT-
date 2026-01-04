from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable
import itertools
import time

from ..errors import ValidationError
from ..quality.assessment import QualityAssessor
from ..quality.performance import timed_call
from ..util.text import truncate_end
from .policies import StrategyBundle
from .task_queue import EvolveTask
from .verifiers import VerifierSuite


@dataclass(frozen=True, slots=True)
class TaskEval:
    task_id: str
    prompt: str
    hard_ok: bool
    ok: bool
    verifier_score: float
    quality_score: float
    wall_ms: int
    failures: list[str]
    verifier_results: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "prompt": truncate_end(self.prompt, max_chars=500),
            "hard_ok": self.hard_ok,
            "ok": self.ok,
            "verifier_score": self.verifier_score,
            "quality_score": self.quality_score,
            "wall_ms": self.wall_ms,
            "failures": self.failures[:50],
            "verifier_results": self.verifier_results,
        }


@dataclass(frozen=True, slots=True)
class BundleEval:
    bundle: dict[str, Any]
    hard_ok: bool
    score: float
    mean_quality: float
    mean_verifier: float
    mean_wall_ms: float
    coverage: float
    tasks: list[TaskEval]
    failure_attribution: dict[str, Any]
    total_failures: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle": self.bundle,
            "hard_ok": self.hard_ok,
            "score": self.score,
            "mean_quality": self.mean_quality,
            "mean_verifier": self.mean_verifier,
            "mean_wall_ms": self.mean_wall_ms,
            "coverage": self.coverage,
            "failure_attribution": self.failure_attribution,
            "total_failures": int(self.total_failures),
            "tasks": [t.to_dict() for t in self.tasks[:50]],
        }


@dataclass(frozen=True, slots=True)
class AutonomousExperimentReport:
    ts_ms: int
    seed: int | None
    tasks: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    baseline: dict[str, Any]
    winner: dict[str, Any]
    updated: bool
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "seed": self.seed,
            "tasks": self.tasks,
            "candidates": self.candidates,
            "baseline": self.baseline,
            "winner": self.winner,
            "updated": self.updated,
            "notes": self.notes,
        }


class MultiTaskExperimentRunner:
    """Select a strategy bundle by evaluating multiple tasks and enforcing hard verifiers.

    - Hard gate: bundle must pass `hard_ok` on every task.
    - Objective: weighted score (quality, verifier score, coverage, cost penalty).
    """

    def __init__(self, assessor: QualityAssessor, verifiers: VerifierSuite | None = None) -> None:
        self._assessor = assessor
        self._verifiers = verifiers or VerifierSuite()

    def generate_candidates(self, *, max_bundles: int = 24) -> list[StrategyBundle]:
        outs = ["default", "structured_sections", "compact"]
        ctxs = ["default", "recent_focus", "summary_heavy"]
        plans = ["default", "risk_first", "strict_checklist"]
        bundles = []
        for o, c, p in itertools.product(outs, ctxs, plans):
            bundles.append(StrategyBundle(output=o, context=c, planning=p))  # type: ignore[arg-type]
        return bundles[:max_bundles]

    def evaluate(
        self,
        *,
        tasks: list[EvolveTask],
        context: dict[str, Any],
        history: list[dict[str, Any]],
        generator: Callable[[StrategyBundle, str], str],
        bundles: list[StrategyBundle] | None = None,
    ) -> list[BundleEval]:
        if not isinstance(context, dict):
            raise ValidationError("context must be dict")
        if not isinstance(history, list):
            raise ValidationError("history must be list")
        if not isinstance(tasks, list) or not tasks:
            raise ValidationError("tasks must be non-empty list")
        if not callable(generator):
            raise ValidationError("generator must be callable")

        # Small history text snapshot for cross-turn consistency check.
        hist_texts: list[str] = []
        for h in history[-20:]:
            if isinstance(h, dict):
                t = h.get("text")
                if isinstance(t, str):
                    hist_texts.append(t)
            elif isinstance(h, str):
                hist_texts.append(h)
        hist_texts = hist_texts[-8:]

        candidates = bundles or self.generate_candidates()
        out: list[BundleEval] = []
        for b in candidates:
            b.validate()
            task_rows: list[TaskEval] = []
            ok_hard_all = True
            ok_all = True
            qual_scores: list[float] = []
            ver_scores: list[float] = []
            wall: list[int] = []
            attr: dict[str, int] = {}
            attr_fail: dict[str, int] = {}
            for t in tasks:
                t.validate()

                def _run_one() -> str:
                    return generator(b, t.prompt)

                out_text, perf = timed_call(_run_one, enable_tracemalloc=False)
                ver = self._verifiers.verify_all(
                    prompt=t.prompt,
                    output_text=out_text,
                    metadata={"bundle": b.to_dict(), "history_texts": hist_texts},
                )
                q = self._assessor.assess_quality(
                    processing_result=out_text,
                    context=context,
                    history=history,
                    expected_result=None,
                    processing_time_s=perf.wall_ms / 1000.0,
                    perf=perf,
                )
                hard_ok = bool(ver.get("hard_ok", False))
                ok = bool(ver.get("ok", False))
                score_v = float(ver.get("score", 0.0))
                score_q = float(q.score)
                ok_hard_all = ok_hard_all and hard_ok
                ok_all = ok_all and ok
                qual_scores.append(score_q)
                ver_scores.append(score_v)
                wall.append(int(perf.wall_ms))

                for name, r in (ver.get("results", {}) or {}).items():
                    if isinstance(name, str) and isinstance(r, dict):
                        attr[name] = attr.get(name, 0) + (0 if bool(r.get("ok", True)) else 1)
                for f in ver.get("failures", []) or []:
                    if isinstance(f, str):
                        attr_fail[f] = attr_fail.get(f, 0) + 1

                task_rows.append(
                    TaskEval(
                        task_id=t.task_id,
                        prompt=t.prompt,
                        hard_ok=hard_ok,
                        ok=ok,
                        verifier_score=score_v,
                        quality_score=score_q,
                        wall_ms=int(perf.wall_ms),
                        failures=[str(x) for x in (ver.get("failures", []) or []) if isinstance(x, str)][:80],
                        verifier_results=ver.get("results", {}) if isinstance(ver.get("results", {}), dict) else {},
                    )
                )

            mean_quality = sum(qual_scores) / max(1, len(qual_scores))
            mean_verifier = sum(ver_scores) / max(1, len(ver_scores))
            mean_wall_ms = float(sum(wall) / max(1, len(wall)))
            coverage = 1.0  # tasks are always executed; keep reserved for future per-domain applicability.

            # Cost penalty: discourage slow bundles without dominating.
            cost_penalty = min(0.25, max(0.0, (mean_wall_ms - 60.0) / 1000.0))
            score = 0.55 * mean_quality + 0.35 * mean_verifier + 0.10 * coverage - cost_penalty
            score = max(0.0, min(1.0, float(score)))

            out.append(
                BundleEval(
                    bundle=b.to_dict(),
                    hard_ok=bool(ok_hard_all),
                    score=score,
                    mean_quality=float(mean_quality),
                    mean_verifier=float(mean_verifier),
                    mean_wall_ms=float(mean_wall_ms),
                    coverage=float(coverage),
                    tasks=task_rows,
                    failure_attribution={
                        "by_verifier_failed_tasks": dict(sorted(attr.items(), key=lambda kv: kv[1], reverse=True)[:50]),
                        "by_failure_code": dict(sorted(attr_fail.items(), key=lambda kv: kv[1], reverse=True)[:50]),
                        "ok_all": bool(ok_all),
                    },
                    total_failures=sum(len(t.failures) for t in task_rows),
                )
            )
        return out

    def pick_winner(self, rows: list[BundleEval]) -> BundleEval:
        if not isinstance(rows, list) or not rows:
            raise ValidationError("rows must be non-empty list")
        passing = [r for r in rows if r.hard_ok]
        if passing:
            passing.sort(key=lambda r: (r.score, r.mean_quality, r.mean_verifier), reverse=True)
            return passing[0]
        rows.sort(key=lambda r: (r.mean_verifier, r.score), reverse=True)
        return rows[0]


def compare_ab(*, baseline: BundleEval, candidate: BundleEval, min_delta: float = 0.01) -> tuple[bool, str]:
    """Decide whether to accept candidate over baseline under hard constraints."""
    if not baseline.hard_ok:
        return False, "baseline failed hard gate (unexpected)"
    if not candidate.hard_ok:
        return False, "candidate failed hard gate"
    # If the baseline has any non-hard failures, require strict reduction to consider it an "improvement".
    if int(baseline.total_failures) > 0 and int(candidate.total_failures) >= int(baseline.total_failures):
        return False, "failures_not_reduced"
    if candidate.score < baseline.score + min_delta:
        return False, "no_improvement"
    return True, "improved"
