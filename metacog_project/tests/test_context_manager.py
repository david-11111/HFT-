from __future__ import annotations

import unittest
from unittest.mock import patch

from metacog.config import ContextBudgets, MetacogConfig
from metacog.context.context_manager import ContextManager
from metacog.errors import BudgetExceededError
from metacog.protocol.messages import MessageEnvelope


class TestContextManager(unittest.TestCase):
    def test_clear_resets_state(self) -> None:
        budgets = ContextBudgets(
            max_messages=6, max_chars_total=800, max_chars_per_message=400, summary_target_chars=200
        )
        cm = ContextManager(budgets)
        cfg = MetacogConfig()
        for i in range(12):
            env = MessageEnvelope(
                protocol_version=cfg.protocol_version,
                message_type="event",
                role="system",
                payload={"text": f"msg{i} " + ("x" * 120)},
            )
            cm.add(env)
        self.assertTrue(cm.snapshot().summarized)

        cm.clear()
        snap = cm.snapshot()
        self.assertEqual(snap.total_messages, 0)
        self.assertEqual(snap.total_chars, 0)
        self.assertEqual(snap.summary, "")
        self.assertFalse(snap.summarized)

    def test_budget_summarization(self) -> None:
        budgets = ContextBudgets(
            max_messages=6, max_chars_total=800, max_chars_per_message=400, summary_target_chars=200
        )
        cm = ContextManager(budgets)
        cfg = MetacogConfig()
        for i in range(12):
            env = MessageEnvelope(
                protocol_version=cfg.protocol_version,
                message_type="event",
                role="system",
                payload={"text": f"msg{i} " + ("x" * 120)},
            )
            cm.add(env)
        snap = cm.snapshot()
        self.assertLessEqual(snap.total_chars, budgets.max_chars_total)
        self.assertLessEqual(snap.total_messages, budgets.max_messages)
        self.assertTrue(snap.summarized)

    def test_add_rejects_message_over_max_chars_per_message(self) -> None:
        budgets = ContextBudgets(
            max_messages=10, max_chars_total=2000, max_chars_per_message=20, summary_target_chars=50
        )
        cm = ContextManager(budgets)
        cfg = MetacogConfig()
        env = MessageEnvelope(
            protocol_version=cfg.protocol_version,
            message_type="event",
            role="system",
            payload={"text": "x" * 21},
        )
        with self.assertRaises(BudgetExceededError):
            cm.add(env)

    def test_enforce_budget_truncates_summary_when_messages_empty(self) -> None:
        budgets = ContextBudgets(
            max_messages=100,
            max_chars_total=100,
            max_chars_per_message=100,
            summary_target_chars=200,
        )
        cm = ContextManager(budgets)
        cfg = MetacogConfig()
        # Add enough text to force repeated summarization until messages are removed,
        # then summary truncation must bring total under max_chars_total.
        for i in range(20):
            env = MessageEnvelope(
                protocol_version=cfg.protocol_version,
                message_type="event",
                role="system",
                payload={"text": f"m{i} " + ("x" * 60)},
            )
            cm.add(env)
        snap = cm.snapshot()
        self.assertLessEqual(snap.total_chars, budgets.max_chars_total)
        self.assertTrue(snap.summarized)

    def test_enforce_budget_raises_when_cannot_reduce(self) -> None:
        budgets = ContextBudgets(
            max_messages=10,
            max_chars_total=100,
            max_chars_per_message=100,
            summary_target_chars=50,
        )
        cm = ContextManager(budgets)
        cm._messages = []
        cm._summary = "ok"
        # Simulate an invariant break: total_chars claims over-budget even though messages are empty
        # and summary isn't longer than max_chars_total, so it cannot be reduced.
        with patch.object(cm, "_total_chars", return_value=budgets.max_chars_total + 1):
            with self.assertRaises(BudgetExceededError):
                cm._enforce_budget_locked()


if __name__ == "__main__":
    unittest.main()
