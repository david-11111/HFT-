from __future__ import annotations

import unittest

from metacog.math.certificate import (
    ProofCertificate,
    verify_certificate,
    make_system2x2_certificate,
    make_quadratic_certificate,
    make_progression_certificate,
    make_neighbors_certificate,
)


class TestMathCertificates(unittest.TestCase):
    def test_system2x2_certificate(self) -> None:
        cert = make_system2x2_certificate(
            a11="2",
            a12="3",
            b1="7",
            a21="1",
            a22="-1",
            b2="1",
            x_exact="2",
            y_exact="1",
        )
        ok, fails, _ = verify_certificate(cert)
        self.assertTrue(ok)
        self.assertEqual(fails, [])

    def test_quadratic_certificate(self) -> None:
        cert = make_quadratic_certificate(
            equation="x^2-5x+6=0",
            a="1",
            b="-5",
            c="6",
            roots=["2", "3"],
        )
        ok, fails, _ = verify_certificate(cert)
        self.assertTrue(ok)
        self.assertEqual(fails, [])

    def test_progression_certificate(self) -> None:
        cert = make_progression_certificate(kind="arithmetic", a1="2", n=5, param="3", query="an", result="14")
        ok, fails, _ = verify_certificate(cert)
        self.assertTrue(ok)
        self.assertEqual(fails, [])

    def test_neighbors_certificate(self) -> None:
        cert = make_neighbors_certificate(center=33, up=31, left=32, right=34, down=35)
        ok, fails, _ = verify_certificate(cert)
        self.assertTrue(ok)
        self.assertEqual(fails, [])


if __name__ == "__main__":
    unittest.main()
