from __future__ import annotations

import os
import unittest
import tempfile
from unittest.mock import patch

from metacog.config import AuditConfig, MetacogConfig, StorageConfig
from metacog.evolution.daemon import AutonomousEvolveDaemon, DaemonConfig
from metacog.errors import ValidationError
from metacog.evolution.autonomous_runner import BundleEval, TaskEval
from metacog.evolution.report_store import StoredReport


class TestAutonomousDaemon(unittest.TestCase):
    def test_peek_and_clear_queue_no_storage(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        dcfg = DaemonConfig(interval_s=0.05, tasks_per_iter=3, max_bundles=6, seed=123, write_reports_to_files=False)
        daemon = AutonomousEvolveDaemon(cfg, dcfg)
        try:
            self.assertEqual(daemon.peek_queue(), [])
            daemon.clear_queue()  # no-op
            self.assertEqual(daemon.peek_queue(), [])
        finally:
            daemon.close()

    def test_peek_and_clear_queue_with_storage(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            cfg = MetacogConfig(
                storage=StorageConfig(enabled=True, path=os.path.join(d, "state.sqlite3")),
                audit=AuditConfig(enabled=False),
            )
            dcfg = DaemonConfig(interval_s=0.05, tasks_per_iter=3, max_bundles=6, seed=123, write_reports_to_files=False)
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                daemon.enqueue("task 1", tags=["a"])
                daemon.enqueue("task 2", tags=["b"])
                items = daemon.peek_queue(limit=10)
                self.assertGreaterEqual(len(items), 2)
                self.assertEqual(items[0]["source"], "user")
                self.assertIn("task_id", items[0])
                self.assertIn("prompt", items[0])

                daemon.clear_queue()
                self.assertEqual(daemon.peek_queue(), [])
            finally:
                daemon.close()

    def test_run_calls_step_and_sleep(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        dcfg = DaemonConfig(interval_s=0.05, tasks_per_iter=3, max_bundles=6, seed=123, write_reports_to_files=False)
        daemon = AutonomousEvolveDaemon(cfg, dcfg)
        try:
            with patch.object(daemon, "step", return_value={"ok": True}) as step:
                with patch("metacog.evolution.daemon.time.sleep") as sleep:
                    daemon.run(max_iters=3)
            self.assertEqual(step.call_count, 3)
            self.assertEqual(sleep.call_count, 2)
        finally:
            daemon.close()

    def test_run_rejects_invalid_max_iters(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        dcfg = DaemonConfig(interval_s=0.05, tasks_per_iter=3, max_bundles=6, seed=123, write_reports_to_files=False)
        daemon = AutonomousEvolveDaemon(cfg, dcfg)
        try:
            for bad in [0, -1, "nope"]:
                with self.assertRaises(ValidationError):
                    daemon.run(max_iters=bad)  # type: ignore[arg-type]
        finally:
            daemon.close()

    def test_step_with_http_source_fetches_and_ignores_bad_remote_items(self) -> None:
        class _FetchRes:
            def __init__(self, tasks):
                self.tasks = tasks

            def to_dict(self):
                return {"ok": True, "tasks": self.tasks}

        with tempfile.TemporaryDirectory() as d:
            cfg = MetacogConfig(
                storage=StorageConfig(enabled=True, path=os.path.join(d, "state.sqlite3")),
                audit=AuditConfig(enabled=False),
            )
            dcfg = DaemonConfig(
                interval_s=0.05,
                tasks_per_iter=1,
                max_bundles=2,
                seed=123,
                write_reports_to_files=False,
                http_url="https://example.com/tasks.json",
                http_allow_hosts=None,
                http_bearer_token="  token  ",
            )
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                self.assertIsNotNone(daemon._http_source)
                assert daemon._http_source is not None

                # Make the evolution step deterministic/fast by mocking evaluation.
                baseline = daemon._engine._policies.active().active.to_dict()
                rows = [
                    BundleEval(
                        bundle=baseline,
                        hard_ok=True,
                        score=0.5,
                        mean_quality=0.5,
                        mean_verifier=0.5,
                        mean_wall_ms=1.0,
                        coverage=1.0,
                        tasks=[
                            TaskEval(
                                task_id="t",
                                prompt="p",
                                hard_ok=True,
                                ok=True,
                                verifier_score=1.0,
                                quality_score=0.5,
                                wall_ms=1,
                                failures=[],
                                verifier_results={},
                            )
                        ],
                        failure_attribution={},
                        total_failures=0,
                    )
                ]
                with patch.object(daemon._runner, "generate_candidates", return_value=[]):
                    with patch.object(daemon._runner, "evaluate", return_value=rows):
                        with patch.object(daemon._runner, "pick_winner", return_value=rows[0]):
                            with patch("metacog.evolution.daemon.compare_ab", return_value=(False, "no_improvement")):
                                with patch.object(
                                    daemon._reports,
                                    "save",
                                    return_value=StoredReport(report_id="r1", ts_ms=1, key="k", sha256="s"),
                                ):
                                    # Remote fetch includes invalid + valid tasks; invalid enqueue is caught and ignored.
                                    with patch.object(
                                        daemon._http_source,
                                        "fetch_tasks",
                                        return_value=_FetchRes(
                                            tasks=[
                                                {"prompt": "remote 1", "tags": ["x"]},
                                                {"prompt": "", "tags": []},
                                            ]
                                        ),
                                    ):
                                        out = daemon.step()
                self.assertTrue(out.get("ok"))
                self.assertIn("source_report", out)
            finally:
                daemon.close()

    def test_daemon_step_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            cfg = MetacogConfig(
                storage=StorageConfig(enabled=True, path=os.path.join(d, "state.sqlite3")),
                audit=AuditConfig(enabled=False),
            )
            dcfg = DaemonConfig(interval_s=0.05, tasks_per_iter=3, max_bundles=6, seed=123, write_reports_to_files=False)
            daemon = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                out = daemon.step()
                self.assertTrue(out.get("ok"))
                self.assertIn("report_id", out)
                self.assertIn("active", out)
            finally:
                daemon.close()


if __name__ == "__main__":
    unittest.main()
