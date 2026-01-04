from __future__ import annotations

from dataclasses import dataclass
import json
from threading import RLock
import time

from ..config import MetacogConfig, QualityRubricWeights, dataclass_dict
from ..errors import ValidationError
from ..storage.sqlite_store import SQLiteStore
from ..util.safe_json import dumps_canonical
from .feedback import Feedback


@dataclass(frozen=True, slots=True)
class LearningState:
    weights: QualityRubricWeights
    total_feedback: int


class LearningAdapter:
    """Conservative learning: bounded updates to rubric weights (safety-first)."""

    _KEY = "learning.weights.v1"
    _COUNT_KEY = "learning.count.v1"

    def __init__(self, config: MetacogConfig, store: SQLiteStore | None) -> None:
        config.validate()
        self._config = config
        self._store = store
        self._lock = RLock()
        self._weights = config.weights
        self._count = 0
        self._load_if_possible()

    def _load_if_possible(self) -> None:
        if not self._store or not self._config.storage.enabled:
            return
        try:
            self._store.open()
            raw = self._store.get(self._KEY)
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict):
                    weights = QualityRubricWeights(**data)
                    weights.validate()
                    self._weights = weights
            cnt = self._store.get(self._COUNT_KEY)
            if cnt and cnt.isdigit():
                self._count = int(cnt)
        except Exception:
            return

    def state(self) -> LearningState:
        with self._lock:
            return LearningState(weights=self._weights, total_feedback=self._count)

    def apply_feedback(self, feedback: Feedback) -> LearningState:
        feedback.validate()
        with self._lock:
            self._count += 1
            w = self._weights
            delta = 0.04
            if feedback.label == "good":
                w = QualityRubricWeights(
                    clarity=min(10.0, w.clarity + delta),
                    completeness=min(10.0, w.completeness + delta),
                    correctness=min(10.0, w.correctness + delta),
                    safety=min(10.0, w.safety + delta / 2),
                    protocol_compliance=min(10.0, w.protocol_compliance + delta / 2),
                    context_fit=min(10.0, w.context_fit + delta / 2),
                )
            elif feedback.label == "unsafe":
                w = QualityRubricWeights(
                    clarity=w.clarity,
                    completeness=w.completeness,
                    correctness=w.correctness,
                    safety=min(10.0, w.safety + delta * 2),
                    protocol_compliance=w.protocol_compliance,
                    context_fit=w.context_fit,
                )
            elif feedback.label == "incomplete":
                w = QualityRubricWeights(
                    clarity=w.clarity,
                    completeness=min(10.0, w.completeness + delta * 2),
                    correctness=w.correctness,
                    safety=w.safety,
                    protocol_compliance=w.protocol_compliance,
                    context_fit=w.context_fit,
                )
            elif feedback.label == "incorrect":
                w = QualityRubricWeights(
                    clarity=w.clarity,
                    completeness=w.completeness,
                    correctness=min(10.0, w.correctness + delta * 2),
                    safety=w.safety,
                    protocol_compliance=w.protocol_compliance,
                    context_fit=w.context_fit,
                )
            elif feedback.label == "unclear":
                w = QualityRubricWeights(
                    clarity=min(10.0, w.clarity + delta * 2),
                    completeness=w.completeness,
                    correctness=w.correctness,
                    safety=w.safety,
                    protocol_compliance=w.protocol_compliance,
                    context_fit=w.context_fit,
                )
            else:  # bad
                w = QualityRubricWeights(
                    clarity=w.clarity,
                    completeness=w.completeness,
                    correctness=w.correctness,
                    safety=min(10.0, w.safety + delta),
                    protocol_compliance=min(10.0, w.protocol_compliance + delta),
                    context_fit=min(10.0, w.context_fit + delta),
                )

            w.validate()
            self._weights = w
            self._persist_if_possible()
            return self.state()

    def _persist_if_possible(self) -> None:
        if not self._store or not self._config.storage.enabled:
            return
        payload = dumps_canonical(dataclass_dict(self._weights))
        if len(payload) > 200_000:
            raise ValidationError("weights payload too large (should never happen)")
        now = int(time.time() * 1000)
        self._store.put(self._KEY, payload, updated_at_ms=now)
        self._store.put(self._COUNT_KEY, str(self._count), updated_at_ms=now)
