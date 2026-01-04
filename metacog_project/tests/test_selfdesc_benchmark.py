from __future__ import annotations

import unittest
from unittest import mock

from metacog.errors import ValidationError
from metacog.selfdesc.benchmark import MicroBench, default_bench_suite


class TestSelfDescBenchmark(unittest.TestCase):
    def test_init_validation(self) -> None:
        with self.assertRaises(ValidationError):
            MicroBench(max_iterations=0)
        with self.assertRaises(ValidationError):
            MicroBench(max_elapsed_s=0)

    def test_run_counts_errors(self) -> None:
        b = MicroBench(max_iterations=50, max_elapsed_s=0.2)

        def bad() -> None:
            raise RuntimeError("x")

        r = b.run("err", bad)
        self.assertGreater(r.iterations, 0)
        self.assertEqual(r.errors, r.iterations)

    def test_run_times_out(self) -> None:
        b = MicroBench(max_iterations=10_000, max_elapsed_s=0.5)
        calls = {"n": 0}

        def ok() -> None:
            calls["n"] += 1

        # perf_counter sequence:
        # start=0.0, loop now=1.0 -> exceeds deadline (0.5) immediately, end=1.1
        with mock.patch("time.perf_counter", side_effect=[0.0, 1.0, 1.1]):
            r = b.run("t", ok)
        self.assertEqual(r.iterations, 0)
        self.assertEqual(r.timeouts, 1)
        self.assertEqual(calls["n"], 0)

    def test_run_name_validation(self) -> None:
        b = MicroBench(max_iterations=1, max_elapsed_s=0.1)
        with self.assertRaises(ValidationError):
            b.run("", lambda: None)
        with self.assertRaises(ValidationError):
            b.run("x" * 81, lambda: None)
        with self.assertRaises(ValidationError):
            b.run("ok", None)  # type: ignore[arg-type]

    def test_default_suite_shape(self) -> None:
        suite = default_bench_suite()
        self.assertTrue(suite)
        names = [n for n, _ in suite]
        self.assertIn("sha256", names)
        self.assertIn("json_dumps", names)
        self.assertIn("split", names)

    def test_default_suite_functions_execute(self) -> None:
        # Execute the suite functions once to cover their internal imports.
        suite = default_bench_suite()
        for _, fn in suite:
            fn()

    def test_benchmark_result_to_dict(self) -> None:
        b = MicroBench(max_iterations=3, max_elapsed_s=0.1)
        r = b.run("ok", lambda: None)
        d = r.to_dict()
        self.assertIn("ops_per_s", d)
        self.assertEqual(d["name"], "ok")


if __name__ == "__main__":
    unittest.main()
