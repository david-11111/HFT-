from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol as TypingProtocol
import re

from ..errors import ValidationError
from ..quality.metrics import detect_risks
from ..quality.scorers import tokenize
from ..util.safe_json import loads_limited


@dataclass(frozen=True, slots=True)
class VerificationResult:
    ok: bool
    score: float
    failures: list[str]
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "score": float(self.score),
            "failures": list(self.failures),
            "details": dict(self.details),
        }


class Verifier(TypingProtocol):
    name: str

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult: ...


class NoSecretsVerifier:
    name = "no_secrets"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        risks = detect_risks(output_text)
        failures = []
        if risks.has_secret_like:
            failures.append("secret_like")
        if risks.has_pii_like:
            failures.append("pii_like")
        score = 1.0 - (0.6 if risks.has_secret_like else 0.0) - (0.2 if risks.has_pii_like else 0.0)
        score = max(0.0, min(1.0, score))
        return VerificationResult(ok=len(failures) == 0, score=score, failures=failures, details={})


class StructureSectionsVerifier:
    name = "sections"

    def __init__(self, required: tuple[str, ...] = ("安全", "测试")) -> None:
        self._required = required

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        failures = []
        for sec in self._required:
            if sec not in output_text:
                failures.append(f"missing:{sec}")
        ok = len(failures) == 0
        score = 1.0 - min(1.0, 0.25 * len(failures))
        return VerificationResult(ok=ok, score=score, failures=failures, details={"required": list(self._required)})


class JsonSchemaLiteVerifier:
    name = "json_schema_lite"

    def __init__(self, *, root_keys: tuple[str, ...] = ("answer",), max_chars: int = 50_000) -> None:
        self._keys = root_keys
        self._max = max_chars

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        failures: list[str] = []
        # Extract first JSON object substring (simple heuristic).
        m = re.search(r"\{.*\}", output_text, flags=re.S)
        if not m:
            return VerificationResult(ok=False, score=0.0, failures=["no_json_object"], details={})
        raw = m.group(0)
        try:
            obj = loads_limited(raw, max_chars=self._max, max_depth=30, max_kv_pairs=10_000, max_list_items=20_000)
        except Exception as e:
            return VerificationResult(
                ok=False,
                score=0.0,
                failures=["json_parse_failed"],
                details={"error": f"{type(e).__name__}"},
            )
        if not isinstance(obj, dict):
            return VerificationResult(ok=False, score=0.0, failures=["json_not_object"], details={})
        for k in self._keys:
            if k not in obj:
                failures.append(f"missing_key:{k}")
        ok = len(failures) == 0
        score = 1.0 - min(1.0, 0.2 * len(failures))
        return VerificationResult(ok=ok, score=score, failures=failures, details={"keys": list(self._keys)})


class VerifierSuite:
    """A bounded verifier suite; outputs a single composite score."""

    def __init__(self, verifiers: list[Verifier] | None = None, *, hard: set[str] | None = None) -> None:
        self._verifiers = list(
            verifiers
            or [
                NoSecretsVerifier(),
                StructureSectionsVerifier(),
                IntraOutputConsistencyVerifier(),
                ConstraintCoverageVerifier(),
                CrossTurnConsistencyVerifier(),
                MathAnswerVerifier(),
                ProofCertificateVerifier(),
            ]
        )
        self._hard = hard or {
            "intra_consistency",
            "constraint_coverage",
            "cross_turn_consistency",
            "proof_certificate",
        }

    def verify_all(self, *, prompt: str, output_text: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(prompt, str) or not isinstance(output_text, str):
            raise ValidationError("prompt/output_text must be str")
        meta = metadata or {}
        if not isinstance(meta, dict):
            raise ValidationError("metadata must be dict")
        results: dict[str, Any] = {}
        scores: list[float] = []
        ok_all = True
        hard_ok = True
        failures: list[str] = []
        for v in self._verifiers:
            r = v.verify(prompt=prompt, output_text=output_text, metadata=meta)
            name = getattr(v, "name", "verifier")
            results[name] = r.to_dict()
            scores.append(float(r.score))
            ok_all = ok_all and bool(r.ok)
            if name in self._hard:
                hard_ok = hard_ok and bool(r.ok)
            failures.extend(r.failures)
        composite = sum(scores) / max(1, len(scores))
        return {
            "ok": ok_all,
            "hard_ok": hard_ok,
            "score": max(0.0, min(1.0, composite)),
            "failures": failures[:200],
            "results": results,
        }


_MUST = re.compile(r"(必须|需要|应当|应该)\s*([^\n。；;]{1,40})")
_MUST_NOT = re.compile(r"(不得|禁止|不要|不允许)\s*([^\n。；;]{1,40})")
_SECT = ("安全", "测试", "使用方法", "运行", "接口")


def _normalize_clause(s: str) -> str:
    s = s.strip().strip("：:，,。.;；")
    s = re.sub(r"\s+", " ", s)
    return s[:80]


class IntraOutputConsistencyVerifier:
    name = "intra_consistency"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        must: set[str] = set()
        must_not: set[str] = set()
        for _, c in _MUST.findall(output_text):
            must.add(_normalize_clause(c))
        for _, c in _MUST_NOT.findall(output_text):
            must_not.add(_normalize_clause(c))
        conflicts = sorted([c for c in must if c and c in must_not])[:20]
        failures = [f"conflict:{c}" for c in conflicts]
        ok = len(failures) == 0
        score = 1.0 - min(1.0, 0.2 * len(conflicts))
        return VerificationResult(ok=ok, score=score, failures=failures, details={"conflicts": conflicts})


class ConstraintCoverageVerifier:
    name = "constraint_coverage"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        # Extract simple constraints from the prompt and check if output addresses them.
        if not isinstance(prompt, str) or not isinstance(output_text, str):
            raise ValidationError("prompt/output_text must be str")
        required: list[str] = []
        for s in _SECT:
            if s in prompt:
                required.append(s)
        # Safety-mechanisms hard requirement only if prompt explicitly asks for mechanisms,
        # not merely mentions "安全" as a header.
        safety_req = any(k in prompt for k in ("稳定", "检测", "边界", "审计", "预算", "超时")) or (
            "安全" in prompt and any(k in prompt for k in ("机制", "防护", "检测"))
        )
        required_cues = required[:]
        failures: list[str] = []
        hits = 0
        for r in required_cues:
            if r in output_text:
                hits += 1
            else:
                failures.append(f"missing:{r}")
        if safety_req:
            safety_hits = sum(1 for k in ("安全", "稳定", "检测", "边界", "超时", "审计", "预算") if k in output_text)
            if safety_hits < 2:
                failures.append("missing:safety_mechanisms")
        total = max(1, len(required_cues) + (1 if safety_req else 0))
        covered = (hits + (1 if (not safety_req or "missing:safety_mechanisms" not in failures) else 0)) / total
        score = max(0.0, min(1.0, covered))
        ok = score >= 0.8 and all(not f.startswith("missing:") for f in failures)
        return VerificationResult(ok=ok, score=score, failures=failures[:50], details={"required": required_cues})


class CrossTurnConsistencyVerifier:
    name = "cross_turn_consistency"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        # Compare to recent history (if provided) to avoid flip-flopping on commitments.
        hist = metadata.get("history_texts", [])
        if hist is None:
            hist = []
        if not isinstance(hist, list):
            hist = []
        hist_texts = [h for h in hist if isinstance(h, str) and h.strip()][-6:]
        if not hist_texts:
            return VerificationResult(ok=True, score=1.0, failures=[], details={"note": "no_history"})

        # Extract must/must_not from history and check against current.
        must: set[str] = set()
        must_not: set[str] = set()
        for h in hist_texts:
            for _, c in _MUST.findall(h):
                must.add(_normalize_clause(c))
            for _, c in _MUST_NOT.findall(h):
                must_not.add(_normalize_clause(c))
        cur_must = {_normalize_clause(c) for _, c in _MUST.findall(output_text)}
        cur_not = {_normalize_clause(c) for _, c in _MUST_NOT.findall(output_text)}

        conflicts = []
        for c in must:
            if c and c in cur_not:
                conflicts.append(f"history_must_vs_now_not:{c}")
        for c in must_not:
            if c and c in cur_must:
                conflicts.append(f"history_not_vs_now_must:{c}")

        # Token overlap proxy: if extremely low overlap, treat as potential drift.
        toks_prev = set(tokenize(" ".join(hist_texts), max_tokens=20_000))
        toks_cur = set(tokenize(output_text, max_tokens=20_000))
        j = (len(toks_prev & toks_cur) / max(1, len(toks_prev | toks_cur))) if toks_prev or toks_cur else 1.0
        failures = conflicts[:30]
        if j < 0.08:
            failures.append("drift:low_token_overlap")
        ok = len(conflicts) == 0
        score = 1.0 - min(1.0, 0.22 * len(conflicts)) - (0.2 if j < 0.08 else 0.0)
        score = max(0.0, min(1.0, score))
        return VerificationResult(ok=ok, score=score, failures=failures, details={"jaccard": j})


class MathAnswerVerifier:
    name = "math_answer"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        # Auto-judge only for simple arithmetic/linear problems we can parse.
        from ..math.solver import MathSolver

        solver = MathSolver()
        sol = solver.solve(prompt)
        if not sol.ok:
            payload = _extract_math_payload(prompt)
            if payload:
                sol = solver.solve(payload)
        if not sol.ok:
            return VerificationResult(ok=True, score=1.0, failures=[], details={"note": "not_applicable"})

        expected = sol.exact.strip()
        if sol.kind == "sequence":
            found_nums = re.findall(r"[+-]?\d+(?:/\d+)?", output_text)
            exp_nums = [s.strip() for s in re.split(r"[，,;；\s]+", expected) if s.strip()]
            ok = set(found_nums) == set(exp_nums) and len(found_nums) >= len(exp_nums)
            if not ok:
                return VerificationResult(
                    ok=False,
                    score=0.0,
                    failures=["wrong_answer"],
                    details={"expected": exp_nums, "found": found_nums[:50], "kind": sol.kind},
                )
            return VerificationResult(ok=True, score=1.0, failures=[], details={"kind": sol.kind})

        if sol.kind == "neighbors":
            found_nums = re.findall(r"[+-]?\d+(?:/\d+)?", output_text)
            exp_nums = re.findall(r"[+-]?\d+(?:/\d+)?", expected)
            ok = set(found_nums) == set(exp_nums) and len(found_nums) >= len(exp_nums)
            return VerificationResult(
                ok=ok,
                score=1.0 if ok else 0.0,
                failures=[] if ok else ["wrong_answer"],
                details={"expected": exp_nums, "found": found_nums[:50], "kind": sol.kind},
            )

        # scalar (arithmetic/linear): take first x=... or number
        m = re.search(r"(x\s*=\s*[+-]?\d+(?:/\d+)?)|([+-]?\d+(?:/\d+)?)", output_text, flags=re.I)
        if not m:
            return VerificationResult(ok=False, score=0.0, failures=["missing_answer_token"], details={"expected": expected})
        token = (m.group(1) or m.group(2) or "").lower().replace("x", "").replace("=", "").strip()
        ok = token == expected or token == sol.answer
        return VerificationResult(
            ok=ok,
            score=1.0 if ok else 0.0,
            failures=[] if ok else ["wrong_answer"],
            details={"expected": expected, "found": token, "kind": sol.kind},
        )


class ProofCertificateVerifier:
    name = "proof_certificate"

    def verify(self, *, prompt: str, output_text: str, metadata: dict[str, Any]) -> VerificationResult:
        from ..math.solver import MathSolver
        from ..math.certificate import ProofCertificate, verify_certificate
        from ..util.safe_json import loads_limited

        solver = MathSolver()
        sol = solver.solve(prompt)
        if not sol.ok:
            payload = _extract_math_payload(prompt)
            if payload:
                sol = solver.solve(payload)
        if not sol.ok:
            return VerificationResult(ok=True, score=1.0, failures=[], details={"note": "not_applicable"})

        # Find a JSON object that looks like a certificate: {"version":"1","kind":...,"payload":...}
        m = re.search(r"\{.*\}", output_text, flags=re.S)
        if not m:
            return VerificationResult(ok=False, score=0.0, failures=["missing_certificate"], details={"expected_kind": sol.kind})
        raw = m.group(0)
        try:
            obj = loads_limited(raw, max_chars=200_000, max_depth=40, max_kv_pairs=50_000, max_list_items=100_000)
        except Exception as e:
            return VerificationResult(ok=False, score=0.0, failures=["certificate_parse_failed"], details={"error": type(e).__name__})
        if not isinstance(obj, dict):
            return VerificationResult(ok=False, score=0.0, failures=["certificate_not_object"], details={})
        try:
            cert = ProofCertificate.from_dict(obj)
        except Exception as e:
            return VerificationResult(ok=False, score=0.0, failures=["certificate_schema_invalid"], details={"error": type(e).__name__})

        ok, fails, details = verify_certificate(cert)
        return VerificationResult(ok=ok, score=1.0 if ok else 0.0, failures=fails or (["invalid"] if not ok else []), details=details)


def _extract_math_payload(prompt: str) -> str:
    # Extract the first math-like substring to avoid failing on natural language wrappers.
    if not isinstance(prompt, str):
        return ""
    m = re.search(r"[0-9xX+\-*/%().= \t]{3,}", prompt)
    if not m:
        return ""
    p = m.group(0).strip()
    # Trim leading/trailing operators/spaces.
    p = p.strip(" \t:：,，。.;；")
    return p
