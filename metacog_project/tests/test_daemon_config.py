from __future__ import annotations

import unittest

from metacog.evolution.daemon import DaemonConfig
from metacog.errors import ValidationError


class TestDaemonConfig(unittest.TestCase):
    def test_validate_ok_defaults(self) -> None:
        DaemonConfig().validate()

    def test_validate_interval_out_of_range(self) -> None:
        for bad in [0.0, 0.01, 61.0]:
            with self.assertRaises(ValidationError):
                DaemonConfig(interval_s=bad).validate()

    def test_validate_interval_type(self) -> None:
        with self.assertRaises(ValidationError):
            DaemonConfig(interval_s="nope").validate()  # type: ignore[arg-type]

    def test_validate_tasks_and_bundles_ranges(self) -> None:
        for bad in [0, -1, 51]:
            with self.assertRaises(ValidationError):
                DaemonConfig(tasks_per_iter=bad).validate()
        for bad in [0, -1, 101]:
            with self.assertRaises(ValidationError):
                DaemonConfig(max_bundles=bad).validate()

    def test_validate_min_delta(self) -> None:
        with self.assertRaises(ValidationError):
            DaemonConfig(min_delta="x").validate()  # type: ignore[arg-type]
        for bad in [-0.1, 0.21]:
            with self.assertRaises(ValidationError):
                DaemonConfig(min_delta=bad).validate()

    def test_validate_seed(self) -> None:
        DaemonConfig(seed=None).validate()
        DaemonConfig(seed=0).validate()
        with self.assertRaises(ValidationError):
            DaemonConfig(seed=-1).validate()
        with self.assertRaises(ValidationError):
            DaemonConfig(seed="x").validate()  # type: ignore[arg-type]

    def test_validate_write_reports_type(self) -> None:
        with self.assertRaises(ValidationError):
            DaemonConfig(write_reports_to_files=1).validate()  # type: ignore[arg-type]

    def test_validate_http_fields(self) -> None:
        with self.assertRaises(ValidationError):
            DaemonConfig(http_url=1).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            DaemonConfig(http_bearer_token=1).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            DaemonConfig(http_allow_hosts="x").validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            DaemonConfig(http_allow_hosts=[1]).validate()  # type: ignore[list-item]


if __name__ == "__main__":
    unittest.main()

