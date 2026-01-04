from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal
import re

from ..errors import ValidationError
from .safe_eval import SafeArithmeticEvaluator
from .linear import LinearEquationSolver


CertificateKind = Literal["arithmetic", "linear", "sequence", "neighbors", "system2x2", "quadratic", "progression"]


def _require_kind(kind: str) -> CertificateKind:
    if kind not in ("arithmetic", "linear", "sequence", "neighbors", "system2x2", "quadratic", "progression"):
        raise ValidationError("invalid certificate kind")
    return kind  # type: ignore[return-value]


def _parse_fraction(s: str) -> Fraction:
    if not isinstance(s, str) or not s:
        raise ValidationError("fraction must be non-empty str")
    if "/" in s:
        a, b = s.split("/", 1)
        return Fraction(int(a.strip()), int(b.strip()))
    return Fraction(int(s.strip()))


@dataclass(frozen=True, slots=True)
class ProofCertificate:
    version: str
    kind: CertificateKind
    payload: dict[str, Any]

    def validate(self) -> None:
        if self.version != "1":
            raise ValidationError("unsupported certificate version")
        _require_kind(self.kind)
        if not isinstance(self.payload, dict):
            raise ValidationError("payload must be dict")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {"version": self.version, "kind": self.kind, "payload": self.payload}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "ProofCertificate":
        if not isinstance(d, dict):
            raise ValidationError("certificate must be dict")
        v = str(d.get("version", ""))
        k = _require_kind(str(d.get("kind", "")))
        p = d.get("payload", {})
        if not isinstance(p, dict):
            raise ValidationError("payload must be dict")
        cert = ProofCertificate(version=v, kind=k, payload=p)
        cert.validate()
        return cert


def make_arithmetic_certificate(*, expr: str, exact: str) -> ProofCertificate:
    if not isinstance(expr, str) or not expr.strip():
        raise ValidationError("expr must be non-empty str")
    if not isinstance(exact, str) or not exact.strip():
        raise ValidationError("exact must be non-empty str")
    return ProofCertificate(
        version="1",
        kind="arithmetic",
        payload={"expr": expr.strip(), "exact": exact.strip()},
    )


def make_linear_certificate(*, equation: str, x_exact: str) -> ProofCertificate:
    if not isinstance(equation, str) or not equation.strip():
        raise ValidationError("equation must be non-empty str")
    if not isinstance(x_exact, str) or not x_exact.strip():
        raise ValidationError("x_exact must be non-empty str")
    return ProofCertificate(
        version="1",
        kind="linear",
        payload={"equation": equation.strip(), "x_exact": x_exact.strip()},
    )


def make_sequence_certificate(
    *, n: int, total: int, parity: str, values: list[int], reason: str = "ok"
) -> ProofCertificate:
    if not isinstance(n, int) or n <= 0:
        raise ValidationError("n must be positive int")
    if not isinstance(total, int):
        raise ValidationError("total must be int")
    if parity not in ("odd", "even"):
        raise ValidationError("parity must be odd|even")
    if not isinstance(values, list) or not all(isinstance(x, int) for x in values):
        raise ValidationError("values must be list[int]")
    if not isinstance(reason, str):
        raise ValidationError("reason must be str")
    return ProofCertificate(
        version="1",
        kind="sequence",
        payload={
            "n": n,
            "total": total,
            "parity": parity,
            "values": values,
            "reason": reason[:200],
        },
    )


def make_neighbors_certificate(
    *, center: int, up: int, left: int, right: int, down: int, reason: str = "ok"
) -> ProofCertificate:
    if not isinstance(center, int):
        raise ValidationError("center must be int")
    if not all(isinstance(v, int) for v in (up, left, right, down)):
        raise ValidationError("neighbors must be int")
    if not isinstance(reason, str):
        raise ValidationError("reason must be str")
    return ProofCertificate(
        version="1",
        kind="neighbors",
        payload={
            "center": center,
            "up": up,
            "left": left,
            "right": right,
            "down": down,
            "reason": reason[:200],
        },
    )


def verify_certificate(cert: ProofCertificate) -> tuple[bool, list[str], dict[str, Any]]:
    """Verify the certificate deterministically.

    Returns: (ok, failures, details)
    """
    cert.validate()
    failures: list[str] = []
    details: dict[str, Any] = {"kind": cert.kind}

    if cert.kind == "arithmetic":
        expr = cert.payload.get("expr", "")
        exact = cert.payload.get("exact", "")
        if not isinstance(expr, str) or not isinstance(exact, str):
            return False, ["bad_payload"], details
        ev = SafeArithmeticEvaluator()
        try:
            val = ev.eval(expr)
        except Exception as e:
            return False, ["eval_failed"], {"error": type(e).__name__}
        exp = _parse_fraction(exact)
        if val != exp:
            failures.append("mismatch")
        details["computed"] = f"{val.numerator}/{val.denominator}" if val.denominator != 1 else str(val.numerator)
        details["expected"] = exact
        return (len(failures) == 0), failures, details

    if cert.kind == "linear":
        eq = cert.payload.get("equation", "")
        x_exact = cert.payload.get("x_exact", "")
        if not isinstance(eq, str) or not isinstance(x_exact, str):
            return False, ["bad_payload"], details
        solver = LinearEquationSolver()
        try:
            sol = solver.solve(eq)
        except Exception as e:
            return False, ["solve_failed"], {"error": type(e).__name__}
        if not sol.ok or sol.x is None:
            return False, ["no_unique_solution"], {"reason": sol.reason}
        exp = _parse_fraction(x_exact)
        if sol.x != exp:
            failures.append("mismatch")
        details["computed"] = f"{sol.x.numerator}/{sol.x.denominator}" if sol.x.denominator != 1 else str(sol.x.numerator)
        details["expected"] = x_exact
        return (len(failures) == 0), failures, details

    if cert.kind == "sequence":
        n = cert.payload.get("n")
        total = cert.payload.get("total")
        parity = cert.payload.get("parity")
        values = cert.payload.get("values")
        if (
            not isinstance(n, int)
            or not isinstance(total, int)
            or parity not in ("odd", "even")
            or not isinstance(values, list)
        ):
            return False, ["bad_payload"], details
        if len(values) != n:
            failures.append("wrong_length")
        if sum(int(x) for x in values if isinstance(x, int)) != total:
            failures.append("sum_mismatch")
        if any((not isinstance(x, int)) for x in values):
            failures.append("non_int_value")
        if parity == "odd" and any((isinstance(x, int) and x % 2 == 0) for x in values):
            failures.append("parity_mismatch")
        if parity == "even" and any((isinstance(x, int) and x % 2 != 0) for x in values):
            failures.append("parity_mismatch")
        if all(isinstance(x, int) for x in values) and len(values) >= 2:
            diffs = [values[i + 1] - values[i] for i in range(len(values) - 1)]
            if any(d != 2 for d in diffs):
                failures.append("not_consecutive_step2")
        details["values_preview"] = values[:20]
        return (len(failures) == 0), failures, details

    if cert.kind == "neighbors":
        try:
            center = int(cert.payload.get("center"))
            up = int(cert.payload.get("up"))
            left = int(cert.payload.get("left"))
            right = int(cert.payload.get("right"))
            down = int(cert.payload.get("down"))
        except Exception:
            return False, ["bad_payload"], details
        vals = [up, left, right, down]
        if len(set(vals)) != 4:
            failures.append("not_distinct")
        expected = {center - 2, center - 1, center + 1, center + 2}
        if set(vals) != expected:
            failures.append("not_consecutive_neighbors")
        details.update({"center": center, "neighbors": {"up": up, "left": left, "right": right, "down": down}})
        return (len(failures) == 0), failures, details

    if cert.kind == "system2x2":
        try:
            a11 = _parse_fraction(str(cert.payload.get("a11", "")))
            a12 = _parse_fraction(str(cert.payload.get("a12", "")))
            b1 = _parse_fraction(str(cert.payload.get("b1", "")))
            a21 = _parse_fraction(str(cert.payload.get("a21", "")))
            a22 = _parse_fraction(str(cert.payload.get("a22", "")))
            b2 = _parse_fraction(str(cert.payload.get("b2", "")))
            x = _parse_fraction(str(cert.payload.get("x_exact", "")))
            y = _parse_fraction(str(cert.payload.get("y_exact", "")))
        except Exception:
            return False, ["bad_payload"], details
        if a11 * x + a12 * y != b1:
            failures.append("eq1_mismatch")
        if a21 * x + a22 * y != b2:
            failures.append("eq2_mismatch")
        details.update({"x": str(x), "y": str(y)})
        return (len(failures) == 0), failures, details

    if cert.kind == "quadratic":
        roots = cert.payload.get("roots")
        if not isinstance(roots, list) or not roots:
            return False, ["bad_payload"], details
        try:
            a = _parse_fraction(str(cert.payload.get("a", "")))
            b = _parse_fraction(str(cert.payload.get("b", "")))
            c = _parse_fraction(str(cert.payload.get("c", "")))
            r = [_parse_fraction(str(x)) for x in roots[:4]]
        except Exception:
            return False, ["bad_payload"], details
        for i, x in enumerate(r):
            if a * x * x + b * x + c != 0:
                failures.append(f"root_mismatch:{i}")
        details.update({"a": str(a), "b": str(b), "c": str(c)})
        return (len(failures) == 0), failures, details

    if cert.kind == "progression":
        kind = cert.payload.get("kind")
        query = cert.payload.get("query")
        n = cert.payload.get("n")
        if kind not in ("arithmetic", "geometric") or query not in ("an", "sn") or not isinstance(n, int):
            return False, ["bad_payload"], details
        try:
            a1 = _parse_fraction(str(cert.payload.get("a1", "")))
            result = _parse_fraction(str(cert.payload.get("result", "")))
        except Exception:
            return False, ["bad_payload"], details
        if kind == "arithmetic":
            d = _parse_fraction(str(cert.payload.get("param", "")))
            if query == "an":
                exp = a1 + (n - 1) * d
            else:
                an = a1 + (n - 1) * d
                exp = Fraction(n) * (a1 + an) / 2
        else:
            r = _parse_fraction(str(cert.payload.get("param", "")))
            if query == "an":
                exp = a1 * (r ** (n - 1))
            else:
                exp = Fraction(n) * a1 if r == 1 else a1 * (r**n - 1) / (r - 1)
        if exp != result:
            failures.append("mismatch")
        details.update({"expected": str(exp), "result": str(result)})
        return (len(failures) == 0), failures, details

    return False, ["unsupported_kind"], details


def make_system2x2_certificate(
    *,
    a11: str,
    a12: str,
    b1: str,
    a21: str,
    a22: str,
    b2: str,
    x_exact: str,
    y_exact: str,
) -> ProofCertificate:
    return ProofCertificate(
        version="1",
        kind="system2x2",
        payload={
            "a11": a11,
            "a12": a12,
            "b1": b1,
            "a21": a21,
            "a22": a22,
            "b2": b2,
            "x_exact": x_exact,
            "y_exact": y_exact,
        },
    )


def make_quadratic_certificate(*, equation: str, a: str, b: str, c: str, roots: list[str]) -> ProofCertificate:
    return ProofCertificate(
        version="1",
        kind="quadratic",
        payload={"equation": equation, "a": a, "b": b, "c": c, "roots": roots},
    )


def make_progression_certificate(*, kind: str, a1: str, n: int, param: str, query: str, result: str) -> ProofCertificate:
    # kind: arithmetic|geometric; param: d or r
    if kind not in ("arithmetic", "geometric"):
        raise ValidationError("progression kind must be arithmetic|geometric")
    if query not in ("an", "sn"):
        raise ValidationError("progression query must be an|sn")
    return ProofCertificate(
        version="1",
        kind="progression",
        payload={"kind": kind, "a1": a1, "n": n, "param": param, "query": query, "result": result},
    )
