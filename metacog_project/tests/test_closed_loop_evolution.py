from __future__ import annotations

import os
import tempfile
import unittest

from metacog.config import MetacogConfig, StorageConfig
from metacog.evolution.daemon import AutonomousEvolveDaemon, DaemonConfig
from metacog.evolution.report_store import ReportStore
from metacog.storage.sqlite_store import SQLiteStore


class TestClosedLoopEvolution(unittest.TestCase):
    def test_step_creates_persisted_report_with_loop_fields(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "state.sqlite3")
            cfg = MetacogConfig(storage=StorageConfig(enabled=True, path=db))
            dcfg = DaemonConfig(
                interval_s=0.05,
                tasks_per_iter=2,
                max_bundles=6,
                seed=123,
                write_reports_to_files=False,
            )
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                daemon.enqueue("求解2x+5=11中的x", tags=["math"])
                out = daemon.step()
                self.assertTrue(out.get("ok"))
                rid = out.get("report_id")
                self.assertIsInstance(rid, str)
                self.assertTrue(rid)
            finally:
                daemon.close()

            with SQLiteStore(db) as store:
                rs = ReportStore(store, directory="metacog_reports")
                report = rs.get(str(rid))
                self.assertIsInstance(report, dict)
                self.assertEqual(report.get("report_id"), rid)
                self.assertIn("assets_snapshot", report)
                self.assertIn("loop", report)
                loop = report.get("loop", {})
                self.assertIn("active_before", loop)
                self.assertIn("active_after", loop)
                self.assertIn("queue_before", loop)
                self.assertIn("queue_after", loop)
                self.assertIn("decision", loop)


if __name__ == "__main__":
    unittest.main()

