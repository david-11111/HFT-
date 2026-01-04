from __future__ import annotations

import time
import unittest

from metacog.runtime.circuit_breaker import CircuitBreaker, CircuitBreakerConfig


class TestCircuitBreaker(unittest.TestCase):
    def test_opens_after_failures(self) -> None:
        cb = CircuitBreaker(CircuitBreakerConfig(failure_window_s=1.0, max_failures=3, open_timeout_s=0.2))
        cb.allow()
        cb.record_failure()
        cb.record_failure()
        cb.record_failure()
        with self.assertRaises(Exception):
            cb.allow()
        time.sleep(0.25)
        cb.allow()  # should be closed again after timeout

    def test_success_decays(self) -> None:
        cb = CircuitBreaker(CircuitBreakerConfig(failure_window_s=10.0, max_failures=5, open_timeout_s=1.0))
        cb.record_failure()
        cb.record_failure()
        before = cb.state()["failures_in_window"]
        cb.record_success()
        after = cb.state()["failures_in_window"]
        self.assertLessEqual(after, before)


if __name__ == "__main__":
    unittest.main()

