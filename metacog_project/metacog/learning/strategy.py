from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any
import random

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class StrategyScore:
    name: str
    pulls: int
    mean_reward: float


class EpsilonGreedyBandit:
    """Tiny multi-armed bandit for strategy adaptation (stdlib-only).

    - Strategies are strings (names).
    - Reward is a float in [0,1], often derived from quality score or feedback.
    """

    def __init__(self, strategies: list[str], *, epsilon: float = 0.1, seed: int | None = None) -> None:
        if not isinstance(strategies, list) or not strategies or not all(isinstance(s, str) and s for s in strategies):
            raise ValidationError("strategies must be non-empty list[str]")
        if not isinstance(epsilon, (float, int)) or float(epsilon) < 0 or float(epsilon) > 1:
            raise ValidationError("epsilon must be in [0,1]")
        self._epsilon = float(epsilon)
        self._rng = random.Random(seed)
        self._lock = RLock()
        self._stats: dict[str, tuple[int, float]] = {s: (0, 0.0) for s in strategies}  # pulls, mean

    def choose(self) -> str:
        with self._lock:
            if self._rng.random() < self._epsilon:
                return self._rng.choice(list(self._stats.keys()))
            # pick max mean reward; break ties randomly
            best = max(v[1] for v in self._stats.values())
            cands = [k for k, v in self._stats.items() if v[1] == best]
            return self._rng.choice(cands)

    def update(self, strategy: str, reward: float) -> None:
        if not isinstance(strategy, str) or not strategy:
            raise ValidationError("strategy must be non-empty str")
        if not isinstance(reward, (float, int)):
            raise ValidationError("reward must be float")
        r = float(reward)
        if r < 0.0 or r > 1.0:
            raise ValidationError("reward must be in [0,1]")
        with self._lock:
            if strategy not in self._stats:
                # bounded: ignore unknown strategies to prevent unbounded growth.
                return
            pulls, mean = self._stats[strategy]
            pulls2 = pulls + 1
            mean2 = mean + (r - mean) / pulls2
            self._stats[strategy] = (pulls2, float(mean2))

    def scores(self) -> list[StrategyScore]:
        with self._lock:
            out = [StrategyScore(name=k, pulls=v[0], mean_reward=v[1]) for k, v in self._stats.items()]
        out.sort(key=lambda x: x.mean_reward, reverse=True)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "epsilon": self._epsilon,
            "scores": [{"name": s.name, "pulls": s.pulls, "mean_reward": s.mean_reward} for s in self.scores()],
        }
