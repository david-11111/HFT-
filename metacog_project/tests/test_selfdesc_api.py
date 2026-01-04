from __future__ import annotations

import unittest
from unittest.mock import patch
import builtins

from metacog.config import AuditConfig, MetacogConfig, StorageConfig
from metacog.self_description import SelfDescriber
from metacog.selfdesc.api import SelfDescriptionService
from metacog.selfdesc.health import HealthMonitor, HealthSnapshot
from metacog.errors import ValidationError


class TestSelfDescriptionService(unittest.TestCase):
    def test_describe_shape_with_mocked_benchmarks_and_health(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        svc = SelfDescriptionService(cfg)
        try:
            fake_health = HealthSnapshot(
                ts_ms=123,
                pid=456,
                thread_count=7,
                uptime_ms=89,
                tracemalloc_enabled=False,
                current_mem_bytes=0,
                peak_mem_bytes=0,
                open_files_hint=None,
            )
            fake_bench = [
                {"name": "b1", "ops_per_s": 1000.0, "errors": 0, "timeouts": 0, "iterations": 10},
                {"name": "b2", "ops_per_s": 500.0, "errors": 1, "timeouts": 0, "iterations": 10},
            ]
            with patch.object(svc, "_benchmarks", return_value=fake_bench):
                with patch.object(svc._health, "snapshot", return_value=fake_health):
                    d = svc.describe()
            for key in ["identity", "runtime", "health", "limits", "boundaries", "capability_score", "benchmarks"]:
                self.assertIn(key, d)
            self.assertEqual(d["health"]["pid"], 456)
            self.assertIsInstance(d["benchmarks"], list)
            self.assertGreaterEqual(len(d["boundaries"]), 1)
        finally:
            svc.close()

    def test_close_calls_health_close(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        svc = SelfDescriptionService(cfg)
        try:
            with patch.object(svc._health, "close") as close:
                svc.close()
                close.assert_called_once()
        finally:
            # Ensure no further cleanup issues if close() was mocked.
            try:
                svc.close()
            except Exception:
                pass


class TestSelfDescriber(unittest.TestCase):
    def test_describe_adds_capabilities(self) -> None:
        cfg = MetacogConfig(storage=StorageConfig(enabled=False), audit=AuditConfig(enabled=False))
        sd = SelfDescriber(cfg)
        try:
            with patch.object(sd._svc, "describe", return_value={"identity": {}, "runtime": {}, "health": {}, "limits": {}, "boundaries": [], "capability_score": {}, "benchmarks": []}):
                out = sd.describe()
            self.assertIn("capabilities", out)
            self.assertIs(out["capabilities"].get("self_description"), True)
        finally:
            sd.close()


class TestHealthMonitor(unittest.TestCase):
    def test_init_validation(self) -> None:
        with self.assertRaises(ValidationError):
            HealthMonitor(enable_tracemalloc=1)  # type: ignore[arg-type]

    def test_snapshot_without_tracemalloc(self) -> None:
        hm = HealthMonitor(enable_tracemalloc=False)
        try:
            with patch.object(hm, "_open_files_hint", return_value=3):
                snap = hm.snapshot()
            d = snap.to_dict()
            self.assertEqual(d["open_files_hint"], 3)
            self.assertFalse(d["tracemalloc_enabled"])
            self.assertGreaterEqual(d["uptime_ms"], 0)
        finally:
            hm.close()

    def test_snapshot_with_tracemalloc_memory_numbers(self) -> None:
        with patch("metacog.selfdesc.health.tracemalloc.is_tracing", return_value=True):
            with patch("metacog.selfdesc.health.tracemalloc.get_traced_memory", return_value=(123, 456)):
                hm = HealthMonitor(enable_tracemalloc=True)
                try:
                    snap = hm.snapshot()
                finally:
                    hm.close()
        self.assertTrue(snap.tracemalloc_enabled)
        self.assertEqual(snap.current_mem_bytes, 123)
        self.assertEqual(snap.peak_mem_bytes, 456)

    def test_open_files_hint_returns_none_on_import_error(self) -> None:
        hm = HealthMonitor(enable_tracemalloc=False)
        real_import = builtins.__import__

        def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name in ("gc", "io"):
                raise ImportError("blocked")
            return real_import(name, globals, locals, fromlist, level)

        try:
            with patch("builtins.__import__", side_effect=fake_import):
                self.assertIsNone(hm._open_files_hint())
        finally:
            hm.close()
