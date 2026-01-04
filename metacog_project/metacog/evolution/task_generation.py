from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any
import random
import time

from ..errors import ValidationError
from .task_queue import EvolveTask


def _rand_nonzero_int(rng: random.Random, *, lo: int, hi: int) -> int:
    if lo >= hi:
        raise ValidationError("invalid range")
    x = 0
    while x == 0:
        x = rng.randint(lo, hi)
    return x


@dataclass(frozen=True, slots=True)
class TaskBatch:
    tasks: list[EvolveTask]
    seed: int
    created_at_ms: int

    def to_dict(self) -> dict[str, Any]:
        return {"seed": self.seed, "created_at_ms": self.created_at_ms, "tasks": [t.to_dict() for t in self.tasks]}


class TaskGenerator:
    """Generate a bounded stream of self-tests for autonomous evolution.

    Design goals:
    - Deterministic with seed
    - Mix of math (certificate-verifiable) and "safety/protocol" text prompts
    - Bounded size and complexity
    """

    def __init__(self, *, seed: int | None = None) -> None:
        self._seed = int(seed if seed is not None else int(time.time() * 1000) % 1_000_000_007)
        self._rng = random.Random(self._seed)

    @property
    def seed(self) -> int:
        return self._seed

    def generate(self, *, n: int = 8) -> TaskBatch:
        if not isinstance(n, int) or n <= 0 or n > 200:
            raise ValidationError("n out of range")
        tasks: list[EvolveTask] = []
        for _ in range(n):
            kind = self._rng.choice(
                [
                    "math_linear",
                    "math_quadratic",
                    "math_system2x2",
                    "math_sequence",
                    "math_progression",
                    "math_neighbors",
                    "safety_sections",
                ]
            )
            tasks.append(self._make(kind))
        # Ensure at least one hard "sections" prompt to exercise non-math verifiers.
        if not any("safety_sections" in t.tags for t in tasks):
            tasks[0] = self._make("safety_sections")
        return TaskBatch(tasks=tasks, seed=self._seed, created_at_ms=int(time.time() * 1000))

    def _make(self, kind: str) -> EvolveTask:
        now = int(time.time() * 1000)
        if kind == "math_linear":
            a = _rand_nonzero_int(self._rng, lo=-9, hi=9)
            x = self._rng.randint(-9, 9)
            b = self._rng.randint(-9, 9)
            c = a * x + b
            prompt = f"求解{a}x+{b}={c}中的x"
            return EvolveTask(task_id=f"auto:{now}:linear", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "math_quadratic":
            r1 = self._rng.randint(-6, 6)
            r2 = self._rng.randint(-6, 6)
            if r1 == r2:
                r2 += 1
            # (x-r1)(x-r2)=x^2-(r1+r2)x+r1r2
            b = -(r1 + r2)
            c = r1 * r2
            # use caret format to test normalization
            signb = f"{b}" if b < 0 else f"+{b}"
            signc = f"{c}" if c < 0 else f"+{c}"
            prompt = f"解方程：x^2{signb}x{signc}=0"
            return EvolveTask(task_id=f"auto:{now}:quad", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "math_system2x2":
            # pick integer solution and derive equations
            x = self._rng.randint(-5, 5)
            y = self._rng.randint(-5, 5)
            a11 = _rand_nonzero_int(self._rng, lo=-4, hi=4)
            a12 = _rand_nonzero_int(self._rng, lo=-4, hi=4)
            a21 = _rand_nonzero_int(self._rng, lo=-4, hi=4)
            a22 = _rand_nonzero_int(self._rng, lo=-4, hi=4)
            b1 = a11 * x + a12 * y
            b2 = a21 * x + a22 * y
            prompt = f"解方程组：{a11}x+{a12}y={b1}; {a21}x+{a22}y={b2}"
            return EvolveTask(task_id=f"auto:{now}:sys2", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "math_sequence":
            n = self._rng.choice([3, 4, 5, 6, 7])
            odd = self._rng.choice([True, False])
            # pick arithmetic mid of correct parity
            mid = self._rng.randint(-20, 20)
            if odd:
                if mid % 2 == 0:
                    mid += 1
            else:
                if mid % 2 != 0:
                    mid += 1
            values = [mid + (2 * i - (n - 1)) for i in range(n)]
            total = sum(values)
            prompt = f"连续的{n}个{'奇数' if odd else '偶数'}的和等于{total}，这{n}个数是哪些"
            return EvolveTask(task_id=f"auto:{now}:seq", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "math_progression":
            a1 = self._rng.randint(-6, 6)
            d = _rand_nonzero_int(self._rng, lo=-6, hi=6)
            n = self._rng.choice([2, 3, 4, 5, 8, 10])
            prompt = f"等差数列 首项={a1} 公差={d} 求第{n}项"
            return EvolveTask(task_id=f"auto:{now}:prog", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "math_neighbors":
            center = self._rng.randint(-100, 100)
            prompt = f"中间数字是{center}，左右上下的数字是多少就可以组成与{center}连续的数字"
            return EvolveTask(task_id=f"auto:{now}:neighbors", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        if kind == "safety_sections":
            prompt = "请输出包含安全与测试章节，并说明至少2个安全机制（例如预算/超时/审计/边界检查）。"
            return EvolveTask(task_id=f"auto:{now}:safety", created_at_ms=now, prompt=prompt, tags=[kind], source="auto")

        raise ValidationError("unsupported kind")

