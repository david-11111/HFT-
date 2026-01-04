from __future__ import annotations

import unittest

from metacog.util.safe_json import loads_limited


class TestSafeJson(unittest.TestCase):
    def test_reject_too_large(self) -> None:
        raw = '"' + ("x" * 2000) + '"'
        with self.assertRaises(Exception):
            loads_limited(raw, max_chars=10, max_depth=10, max_kv_pairs=10, max_list_items=10)

    def test_depth_limit(self) -> None:
        # Build nested lists beyond depth 6
        raw = "[" * 10 + "0" + "]" * 10
        with self.assertRaises(Exception):
            loads_limited(raw, max_chars=1000, max_depth=6, max_kv_pairs=100, max_list_items=100)

    def test_kv_pairs_limit(self) -> None:
        raw = "{" + ",".join([f"\"k{i}\":0" for i in range(30)]) + "}"
        with self.assertRaises(Exception):
            loads_limited(raw, max_chars=5000, max_depth=10, max_kv_pairs=10, max_list_items=100)

    def test_list_items_limit(self) -> None:
        raw = "[" + ",".join(["0"] * 50) + "]"
        with self.assertRaises(Exception):
            loads_limited(raw, max_chars=5000, max_depth=10, max_kv_pairs=100, max_list_items=10)


if __name__ == "__main__":
    unittest.main()

