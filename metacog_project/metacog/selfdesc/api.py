from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import MetacogConfig
from ..errors import ValidationError
from .benchmark import MicroBench, default_bench_suite
from .capability import CapabilityBoundary, score_from_benchmarks
from .health import HealthMonitor
from .identity import Identity, RuntimeFingerprint


@dataclass(frozen=True, slots=True)
class SelfDescription:
    identity: dict[str, Any]
    runtime: dict[str, Any]
    health: dict[str, Any]
    limits: dict[str, Any]
    boundaries: list[dict[str, Any]]
    capability_score: dict[str, Any]
    benchmarks: list[dict[str, Any]]


class SelfDescriptionService:
    """Aggregates self-description, limits, health, and capability estimation."""

    def __init__(self, config: MetacogConfig) -> None:
        config.validate()
        self._config = config
        self._identity = Identity.new(config.agent_name, config.protocol_version)
        self._runtime = RuntimeFingerprint.detect()
        self._health = HealthMonitor(enable_tracemalloc=True)
        self._bench = MicroBench(max_iterations=30_000, max_elapsed_s=min(0.35, config.safety.soft_timeout_s / 3))

    def close(self) -> None:
        self._health.close()

    def describe(self) -> dict[str, Any]:
        boundaries = self._boundaries()
        bench_res = self._benchmarks()
        ops = sum(b.get("ops_per_s", 0.0) for b in bench_res) / max(1, len(bench_res))
        errors = sum(int(b.get("errors", 0)) for b in bench_res)
        timeouts = sum(int(b.get("timeouts", 0)) for b in bench_res)
        total = sum(int(b.get("iterations", 0)) for b in bench_res)
        error_rate = (errors / max(1, total))
        timeout_rate = (timeouts / max(1, len(bench_res)))
        score = score_from_benchmarks(ops_per_s=float(ops), error_rate=float(error_rate), timeout_rate=float(timeout_rate))

        return {
            "identity": self._identity.to_dict(),
            "runtime": self._runtime.to_dict(),
            "health": self._health.snapshot().to_dict(),
            "limits": {
                "context": {
                    "max_messages": self._config.budgets.max_messages,
                    "max_chars_total": self._config.budgets.max_chars_total,
                    "max_chars_per_message": self._config.budgets.max_chars_per_message,
                    "summary_target_chars": self._config.budgets.summary_target_chars,
                },
                "safety": {
                    "max_json_chars": self._config.safety.max_json_chars,
                    "max_json_depth": self._config.safety.max_json_depth,
                    "max_kv_pairs": self._config.safety.max_kv_pairs,
                    "max_list_items": self._config.safety.max_list_items,
                    "max_text_chars": self._config.safety.max_text_chars,
                    "max_lines": self._config.safety.max_lines,
                    "soft_timeout_s": self._config.safety.soft_timeout_s,
                },
                "memory": {
                    "max_items": self._config.memory.max_items,
                    "max_chars": self._config.memory.max_chars,
                    "default_ttl_s": self._config.memory.default_ttl_s,
                },
            },
            "boundaries": [b.to_dict() for b in boundaries],
            "capability_score": score.to_dict(),
            "benchmarks": bench_res,
        }

    def _boundaries(self) -> list[CapabilityBoundary]:
        # Make limitations explicit for safety.
        out = [
            CapabilityBoundary(
                name="no_external_network",
                description="Does not perform external network requests by default.",
                supported=True,
                notes="This prototype keeps integrations local unless explicitly enabled.",
            ),
            CapabilityBoundary(
                name="no_ground_truth",
                description="Cannot guarantee factual correctness without ground truth.",
                supported=True,
                notes="Quality assessment uses proxy metrics when expected_result is not provided.",
            ),
            CapabilityBoundary(
                name="bounded_context",
                description="Maintains bounded context with summarization to prevent overflow.",
                supported=True,
                notes="Old messages may be summarized; critical constraints should be restated.",
            ),
            CapabilityBoundary(
                name="deterministic_algorithms",
                description="Core algorithms are deterministic and dependency-free.",
                supported=True,
                notes="Designed for stability and reproducibility.",
            ),
        ]
        for b in out:
            b.validate()
        return out

    def _benchmarks(self) -> list[dict[str, Any]]:
        suite = default_bench_suite()
        res = []
        for name, fn in suite:
            r = self._bench.run(name, fn)
            res.append(r.to_dict())
        return res

