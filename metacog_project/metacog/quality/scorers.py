from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import difflib
import math
import re

from ..errors import ValidationError
from ..util.text import estimate_tokens, normalize_whitespace, truncate_end


_WORD = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_NEGATION = re.compile(r"\b(不|不要|不得|禁止|never|not|no)\b", re.I)
_UNCERTAINTY = re.compile(r"\b(可能|大概|也许|不确定|无法确认|maybe|probably|uncertain)\b", re.I)


def tokenize(text: str, *, max_tokens: int = 50_000) -> list[str]:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    tokens = _WORD.findall(text.lower())
    if len(tokens) > max_tokens:
        tokens = tokens[:max_tokens]
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def overlap_ratio(a: list[str], b: list[str]) -> float:
    if not a or not b:
        return 0.0
    sa = set(a)
    sb = set(b)
    return jaccard(sa, sb)


def sequence_similarity(a: str, b: str, *, max_chars: int = 80_000) -> float:
    if not isinstance(a, str) or not isinstance(b, str):
        raise ValidationError("a/b must be str")
    a2 = a[:max_chars]
    b2 = b[:max_chars]
    return difflib.SequenceMatcher(a=a2, b=b2).ratio()


def negation_signal(text: str) -> float:
    # Proportion of negation tokens to estimated tokens (bounded).
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    n = len(_NEGATION.findall(text))
    t = max(1, estimate_tokens(text))
    return min(1.0, n / max(1, t // 20))


def uncertainty_signal(text: str) -> float:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    n = len(_UNCERTAINTY.findall(text))
    t = max(1, estimate_tokens(text))
    return min(1.0, n / max(1, t // 25))


@dataclass(frozen=True, slots=True)
class AccuracyInputs:
    result_text: str
    expected_text: str | None = None


def calculate_accuracy(inputs: AccuracyInputs) -> float:
    """Accuracy in [0,1].

    - If expected_text is present: use string + token similarity.
    - Otherwise: use proxy accuracy based on internal consistency and uncertainty level.
    """
    if not isinstance(inputs, AccuracyInputs):
        raise ValidationError("inputs must be AccuracyInputs")
    out = normalize_whitespace(inputs.result_text)
    if inputs.expected_text is None:
        # Proxy: penalize high uncertainty, reward structured output.
        u = uncertainty_signal(out)
        # Heuristic: more structure often correlates with fewer omissions.
        has_bullets = ("- " in out) or ("\n1." in out) or ("\n2." in out)
        has_sections = ("\n##" in out) or ("\n【" in out)
        base = 0.62 + (0.06 if has_bullets else 0.0) + (0.06 if has_sections else 0.0)
        score = base - (0.18 * u)
        return max(0.0, min(1.0, score))

    exp = normalize_whitespace(inputs.expected_text)
    ssim = sequence_similarity(out, exp)
    toks_out = tokenize(out, max_tokens=40_000)
    toks_exp = tokenize(exp, max_tokens=40_000)
    tsim = overlap_ratio(toks_out, toks_exp)
    # Combine: Sequence similarity captures ordering; token overlap captures content.
    score = 0.65 * ssim + 0.35 * tsim
    return max(0.0, min(1.0, score))


@dataclass(frozen=True, slots=True)
class ConsistencyInputs:
    result_text: str
    history_texts: list[str]


def calculate_consistency(inputs: ConsistencyInputs) -> float:
    """Consistency in [0,1] against a bounded history (recent outputs)."""
    if not isinstance(inputs, ConsistencyInputs):
        raise ValidationError("inputs must be ConsistencyInputs")
    out = normalize_whitespace(inputs.result_text)
    hist = [normalize_whitespace(x) for x in inputs.history_texts if isinstance(x, str) and x.strip()]
    if not hist:
        return 0.75

    out_tokens = tokenize(out, max_tokens=30_000)
    out_set = set(out_tokens)
    sims = []
    contradictions = 0
    for h in hist[-10:]:
        ht = tokenize(h, max_tokens=30_000)
        sims.append(jaccard(out_set, set(ht)))
        # Contradiction proxy: negation signal differs sharply.
        if abs(negation_signal(out) - negation_signal(h)) > 0.7:
            contradictions += 1

    avg = sum(sims) / max(1, len(sims))
    penalty = min(0.25, contradictions * 0.12)
    score = avg + 0.15 - penalty
    return max(0.0, min(1.0, score))


@dataclass(frozen=True, slots=True)
class RelevanceInputs:
    result_text: str
    context_text: str


def _tf(text: str) -> dict[str, int]:
    toks = tokenize(text, max_tokens=50_000)
    freq: dict[str, int] = {}
    for t in toks:
        freq[t] = freq.get(t, 0) + 1
    return freq


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for k, va in a.items():
        na += va * va
        vb = b.get(k)
        if vb is not None:
            dot += va * vb
    for vb in b.values():
        nb += vb * vb
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / math.sqrt(na * nb)


def _tfidf(text: str, *, idf: dict[str, float]) -> dict[str, float]:
    tf = _tf(text)
    out: dict[str, float] = {}
    for t, c in tf.items():
        out[t] = float(c) * float(idf.get(t, 0.0))
    return out


def calculate_relevance(inputs: RelevanceInputs) -> float:
    """Relevance in [0,1] between output and context using tiny TF-IDF."""
    if not isinstance(inputs, RelevanceInputs):
        raise ValidationError("inputs must be RelevanceInputs")
    out = normalize_whitespace(inputs.result_text)
    ctx = normalize_whitespace(inputs.context_text)
    if not ctx.strip():
        return 0.6

    tf_out = _tf(out)
    tf_ctx = _tf(ctx)
    # Compute IDF on this tiny corpus (out + ctx).
    idf: dict[str, float] = {}
    for t in set(tf_out) | set(tf_ctx):
        df = 0
        if t in tf_out:
            df += 1
        if t in tf_ctx:
            df += 1
        idf[t] = math.log((2 + 1) / (df + 1)) + 1.0

    v_out = _tfidf(out, idf=idf)
    v_ctx = _tfidf(ctx, idf=idf)
    sim = _cosine(v_out, v_ctx)
    # If the output is extremely short, dampen.
    if estimate_tokens(out) < 30:
        sim *= 0.85
    return max(0.0, min(1.0, sim))


@dataclass(frozen=True, slots=True)
class TimelinessInputs:
    processing_time_s: float
    soft_timeout_s: float


def calculate_timeliness(inputs: TimelinessInputs) -> float:
    """Timeliness score in [0,1] based on processing time vs soft timeout."""
    if not isinstance(inputs, TimelinessInputs):
        raise ValidationError("inputs must be TimelinessInputs")
    t = float(inputs.processing_time_s)
    budget = max(0.01, float(inputs.soft_timeout_s))
    if t <= 0:
        return 1.0
    # A smooth decay: at budget -> ~0.5; at 2*budget -> ~0.27
    score = math.exp(-t / budget)
    return max(0.0, min(1.0, score))


@dataclass(frozen=True, slots=True)
class ConfidenceInputs:
    quality_score: float
    accuracy: float
    consistency: float
    relevance: float
    safety_penalty: float


def calculate_confidence(inputs: ConfidenceInputs) -> float:
    """Confidence in [0,1] using a bounded logistic map with penalties."""
    if not isinstance(inputs, ConfidenceInputs):
        raise ValidationError("inputs must be ConfidenceInputs")
    q = float(inputs.quality_score)
    base = 0.55 * q + 0.2 * float(inputs.accuracy) + 0.15 * float(inputs.consistency) + 0.1 * float(inputs.relevance)
    base -= float(inputs.safety_penalty)
    # Logistic-like squashing centered at 0.65
    z = (base - 0.65) * 7.0
    conf = 1.0 / (1.0 + math.exp(-z))
    return max(0.0, min(1.0, conf))


def summarize_for_debug(text: str, *, max_chars: int = 240) -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be str")
    t = normalize_whitespace(text, preserve_newlines=False)
    return truncate_end(t, max_chars=max_chars)

