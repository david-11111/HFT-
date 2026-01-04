from __future__ import annotations

import unittest

from metacog.runtime.resource_monitor import ResourceMonitor


class TestResourceMonitor(unittest.TestCase):
    def test_snapshot_basic(self) -> None:
        with ResourceMonitor(enable_tracemalloc=True, max_deltas=3) as rm:
            _ = [0] * 10_000
            stats = rm.snapshot()
            self.assertGreaterEqual(stats.elapsed_ms, 0)
            # tracemalloc may be disabled in some environments, but should not crash.
            self.assertIsInstance(stats.tracemalloc_enabled, bool)


if __name__ == "__main__":
    unittest.main()

