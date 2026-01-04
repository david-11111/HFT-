from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.selfdesc.capability import CapabilityBoundary, score_from_benchmarks


class TestSelfDescCapability(unittest.TestCase):
    def test_boundary_validation(self) -> None:
        b = CapabilityBoundary(name="x", description="d", supported=True, notes="n")
        self.assertEqual(b.to_dict()["name"], "x")
        with self.assertRaises(ValidationError):
            CapabilityBoundary(name="", description="d", supported=True).validate()
        with self.assertRaises(ValidationError):
            CapabilityBoundary(name="x" * 100, description="d", supported=True).validate()
        with self.assertRaises(ValidationError):
            CapabilityBoundary(name="x", description=123, supported=True).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CapabilityBoundary(name="x", description="d", supported="yes").validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CapabilityBoundary(name="x", description="d", supported=True, notes="x" * 3000).validate()

    def test_score_validation(self) -> None:
        with self.assertRaises(ValidationError):
            score_from_benchmarks(ops_per_s=-1, error_rate=0.0, timeout_rate=0.0)
        with self.assertRaises(ValidationError):
            score_from_benchmarks(ops_per_s=1, error_rate=-0.1, timeout_rate=0.0)
        with self.assertRaises(ValidationError):
            score_from_benchmarks(ops_per_s=1, error_rate=0.0, timeout_rate=1.1)

    def test_score_clamps_and_penalizes(self) -> None:
        s = score_from_benchmarks(ops_per_s=0.0, error_rate=0.0, timeout_rate=0.0)
        d = s.to_dict()
        self.assertGreaterEqual(d["speed"], 0.0)
        self.assertLessEqual(d["speed"], 1.0)
        self.assertEqual(d["accuracy"], 1.0)
        self.assertEqual(d["robustness"], 1.0)

        s2 = score_from_benchmarks(ops_per_s=1000.0, error_rate=0.5, timeout_rate=0.5)
        self.assertLess(s2.accuracy, 1.0)
        self.assertLess(s2.robustness, 1.0)


if __name__ == "__main__":
    unittest.main()
