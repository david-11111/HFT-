from __future__ import annotations

import os
import tempfile
import unittest

from metacog.config import MetacogConfig, StorageConfig
from metacog.evolution.daemon import AutonomousEvolveDaemon, DaemonConfig
from metacog.evolution.policies import StrategyBundle
from metacog.evolution.report_store import ReportStore
from metacog.storage.sqlite_store import SQLiteStore


class TestEvolutionGates(unittest.TestCase):
    def test_update_requires_failure_reduction_when_baseline_has_failures(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            dcfg = DaemonConfig(
                interval_s=0.05,
                tasks_per_iter=1,
                max_bundles=18,
                seed=123,
                min_delta=0.0,
                write_reports_to_files=False,
            )
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                # Force a baseline policy that tends to miss "安全/测试" sections (non-hard failures),
                # so an improvement is objectively measurable.
                daemon._engine._policies.set_active(StrategyBundle(output="json_first", context="default", planning="default"))
                daemon.enqueue("请简要说明系统如何处理输入。", tags=["gate"])
                out = daemon.step()
                self.assertTrue(out.get("ok"))
                self.assertTrue(out.get("updated"))
                self.assertEqual(out.get("decision"), "improved")
                rid = str(out.get("report_id", ""))
            finally:
                daemon.close()

            with SQLiteStore(db) as store:
                rs = ReportStore(store, directory="metacog_reports")
                rep = rs.get(rid)
                self.assertIsInstance(rep, dict)
                baseline = rep.get("baseline", {})
                winner = rep.get("winner", {})
                self.assertTrue(bool(baseline.get("hard_ok")))
                self.assertTrue(bool(winner.get("hard_ok")))
                self.assertGreater(int(baseline.get("total_failures", 0)), 0)
                self.assertLess(int(winner.get("total_failures", 0)), int(baseline.get("total_failures", 0)))
                self.assertGreaterEqual(float(winner.get("score", 0.0)), float(baseline.get("score", 0.0)))

    def test_monotonic_non_degradation_across_steps(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            dcfg = DaemonConfig(
                interval_s=0.05,
                tasks_per_iter=1,
                max_bundles=18,
                seed=123,
                min_delta=0.0,
                write_reports_to_files=False,
            )
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                daemon._engine._policies.set_active(StrategyBundle(output="json_first", context="default", planning="default"))
                report_ids: list[str] = []
                for _ in range(3):
                    daemon.enqueue("请简要说明系统如何处理输入。", tags=["gate"])
                    out = daemon.step()
                    self.assertTrue(out.get("ok"))
                    report_ids.append(str(out.get("report_id", "")))
                    # Regression suite must remain stable.
                    reg = daemon._engine.regression()
                    self.assertEqual(int(reg.get("passed", 0)), int(reg.get("total", 0)))
            finally:
                daemon.close()

            with SQLiteStore(db) as store:
                rs = ReportStore(store, directory="metacog_reports")
                for rid in report_ids:
                    rep = rs.get(rid)
                    self.assertIsInstance(rep, dict)
                    baseline = rep.get("baseline", {})
                    winner = rep.get("winner", {})
                    self.assertTrue(bool(baseline.get("hard_ok")))
                    self.assertTrue(bool(winner.get("hard_ok")))
                    # If baseline has failures, winner must reduce them (gate).
                    bfail = int(baseline.get("total_failures", 0))
                    wfail = int(winner.get("total_failures", 0))
                    if bfail > 0:
                        self.assertLess(wfail, bfail)
                    # Score should not decrease relative to baseline.
                    self.assertGreaterEqual(float(winner.get("score", 0.0)), float(baseline.get("score", 0.0)))


if __name__ == "__main__":
    unittest.main()
