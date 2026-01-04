from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable
import itertools
import time

from ..errors import ValidationError
from ..quality.assessment import QualityAssessor
from ..quality.performance import timed_call
from .policies import StrategyBundle
from .verifiers import VerifierSuite


@dataclass(frozen=True, slots=True)
class ExperimentReport:
    ts_ms: int
    candidates: list[dict[str, Any]]
    winner: dict[str, Any]
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "candidates": self.candidates,
            "winner": self.winner,
            "notes": self.notes,
        }


class ExperimentRunner:
    """Run bounded experiments over strategy bundles and pick the best by verifiers + quality."""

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
        # keep bounded
        return bundles[:max_bundles]

    def run(
        self,
        *,
        prompt: str,
        context: dict[str, Any],
        history: list[dict[str, Any]],
        generator: Callable[[StrategyBundle], str],
        bundles: list[StrategyBundle] | None = None,
    ) -> ExperimentReport:
        if not isinstance(prompt, str) or not prompt:
            raise ValidationError("prompt must be non-empty str")
        if not isinstance(context, dict):
            raise ValidationError("context must be dict")
        if not isinstance(history, list):
            raise ValidationError("history must be list")
        if not callable(generator):
            raise ValidationError("generator must be callable")

        candidates = bundles or self.generate_candidates()
        scored: list[dict[str, Any]] = []
        passing: list[dict[str, Any]] = []
        for b in candidates:
            b.validate()

            def _run_one() -> str:
                return generator(b)

            out_text, perf = timed_call(_run_one, enable_tracemalloc=False)
            hist_texts: list[str] = []
            for h in history[-20:]:
                if isinstance(h, dict):
                    t = h.get("text")
                    if isinstance(t, str):
                        hist_texts.append(t)
                elif isinstance(h, str):
                    hist_texts.append(h)
            ver = self._verifiers.verify_all(
                prompt=prompt,
                output_text=out_text,
                metadata={"bundle": b.to_dict(), "history_texts": hist_texts[-8:]},
            )
            q = self._assessor.assess_quality(
                processing_result=out_text,
                context=context,
                history=history,
                expected_result=None,
                processing_time_s=perf.wall_ms / 1000.0,
                perf=perf,
            )
            row = (
                {
                    "bundle": b.to_dict(),
                    "hard_ok": bool(ver.get("hard_ok", False)),
                    "objective": float(q.score),
                    "tie_breaker": float(ver["score"]),
                    "verifiers": ver,
                    "quality": {
                        "score": q.score,
                        "confidence": q.confidence,
                        "components": q.components.to_dict(),
                        "warnings": q.warnings[:20],
                    },
                    "perf": perf.to_dict(),
                }
            )
            scored.append(row)
            if row["hard_ok"]:
                passing.append(row)

        # Hard gate: only consider passing candidates; if none, keep best by verifier score.
        if passing:
            passing.sort(key=lambda x: (x["objective"], x["tie_breaker"]), reverse=True)
            winner = passing[0]
            notes = "hard_gate=hard_ok; primary=quality_score; tie=verifier_score"
        else:
            scored.sort(key=lambda x: x["tie_breaker"], reverse=True)
            winner = scored[0] if scored else {"bundle": StrategyBundle().to_dict(), "objective": 0.0, "hard_ok": False}
            notes = "no candidate passed hard gate; winner by verifier score only"
        return ExperimentReport(
            ts_ms=int(time.time() * 1000),
            candidates=scored[:24],
            winner=winner,
            notes=notes,
        )
