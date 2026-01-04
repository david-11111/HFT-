from __future__ import annotations

import unittest

from metacog.intent.workspace import IntentWorkspace, candidates_to_text
from metacog.util.limits import SizeBudget
from metacog.errors import ValidationError


class TestIntentWorkspace(unittest.TestCase):
    def test_ingest_sets_active_and_queue(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000)
        ranked = ws.ingest("请写代码。要求安全。再写测试。")
        self.assertIsNotNone(ranked)
        self.assertIsNotNone(ws.active())
        self.assertGreaterEqual(len(ws.history()), 1)

    def test_pop_next_returns_none_when_queue_empty(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000)
        self.assertIsNone(ws.pop_next())

    def test_pop_next_advances_active(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000)
        ws.ingest("第一句。第二句。第三句。第四句。第五句。")
        q0 = ws.queue()
        self.assertGreaterEqual(len(q0), 1)
        nxt = ws.pop_next()
        self.assertIsNotNone(nxt)
        self.assertEqual(ws.active(), nxt)
        self.assertGreaterEqual(len(ws.history()), 2)

    def test_clear_resets_state(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000)
        ws.ingest("请写代码。要求安全。再写测试。")
        ws.clear()
        self.assertIsNone(ws.active())
        self.assertEqual(ws.queue(), [])
        self.assertEqual(ws.history(), [])

    def test_enforce_budget_limits_history_items(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000, budget=SizeBudget(max_items=3, max_chars=100000))
        for i in range(10):
            ws.ingest(f"第{i}句。再来一句。要求安全与测试。")
        self.assertLessEqual(len(ws.history()), 3)

    def test_enforce_budget_limits_history_chars(self) -> None:
        ws = IntentWorkspace(max_text_chars=10000, max_lines=1000, budget=SizeBudget(max_items=200, max_chars=300))
        for i in range(30):
            ws.ingest(f"第{i}句。要求安全与测试。{'x'*80}")
        # Internal approximation uses summaries; ensure it stayed within budget.
        snap = ws.snapshot()
        approx = 0
        if snap.active and isinstance(snap.active.get("candidate"), dict):
            approx += len(str(snap.active["candidate"].get("summary", "")))
        for r in snap.queue:
            approx += len(str(r.get("candidate", {}).get("summary", "")))
        for r in snap.history:
            approx += len(str(r.get("candidate", {}).get("summary", "")))
        self.assertLessEqual(approx, 300)


class TestCandidatesToText(unittest.TestCase):
    def test_validation(self) -> None:
        with self.assertRaises(ValidationError):
            candidates_to_text("nope")  # type: ignore[arg-type]

    def test_ignores_non_candidate_items(self) -> None:
        out = candidates_to_text([{"summary": "x"}])  # type: ignore[list-item]
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()

