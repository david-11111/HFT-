from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from metacog.errors import ValidationError
from metacog.security.pathing import PathPolicy, normalize_and_validate_path


class TestPathing(unittest.TestCase):
    def test_reject_absolute_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            policy = PathPolicy(base_dir=base)
            with self.assertRaises(ValidationError):
                normalize_and_validate_path(str(base / "x.txt"), policy)

    def test_reject_traversal_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            policy = PathPolicy(base_dir=base)
            with self.assertRaises(ValidationError):
                normalize_and_validate_path("../x.txt", policy)

    def test_allows_safe_relative(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            policy = PathPolicy(base_dir=base)
            p = normalize_and_validate_path("subdir/x.txt", policy)
            s = str(p).replace("/", "\\").lower()
            self.assertTrue(s.endswith("subdir\\x.txt"))


if __name__ == "__main__":
    unittest.main()
