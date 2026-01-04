from __future__ import annotations

import unittest

from metacog.intent.plan import PlanManager


class TestPlanManager(unittest.TestCase):
    def test_default_plan(self) -> None:
        pm = PlanManager()
        pm.reset(intent_id="intent-1")
        plan = pm.propose_default_plan(intent_text="请写高质量代码，要求安全稳定。")
        self.assertEqual(plan["intent_id"], "intent-1")
        self.assertGreaterEqual(len(plan["tasks"]), 3)
        statuses = [t["status"] for t in plan["tasks"]]
        self.assertIn("doing", statuses)

    def test_dependency_validation(self) -> None:
        pm = PlanManager()
        pm.reset(intent_id="i")
        t1 = pm.add_task(title="a")
        t2 = pm.add_task(title="b", depends_on=[t1.task_id])
        pm.validate_dependencies()
        pm.set_status(t2.task_id, "doing")
        snap = pm.export()
        self.assertEqual(snap["intent_id"], "i")


if __name__ == "__main__":
    unittest.main()

