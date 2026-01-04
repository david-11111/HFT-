from __future__ import annotations

import json
from typing import Any
from dataclasses import is_dataclass, asdict
from pathlib import Path

from ..errors import ValidationError, BudgetExceededError


def _walk_iterative(value: Any, *, max_depth: int, max_kv_pairs: int, max_list_items: int) -> None:
    """Validate JSON-like structure bounds without recursion."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    kv_pairs = 0
    list_items = 0

    while stack:
        node, depth = stack.pop()
        if depth > max_depth:
            raise BudgetExceededError(f"JSON depth exceeded: {depth} > {max_depth}")
        if isinstance(node, dict):
            kv_pairs += len(node)
            if kv_pairs > max_kv_pairs:
                raise BudgetExceededError(f"JSON key/value pairs exceeded: > {max_kv_pairs}")
            for k, v in node.items():
                if not isinstance(k, str):
                    raise ValidationError("JSON object keys must be strings")
                stack.append((v, depth + 1))
        elif isinstance(node, list):
            list_items += len(node)
            if list_items > max_list_items:
                raise BudgetExceededError(f"JSON list items exceeded: > {max_list_items}")
            for item in node:
                stack.append((item, depth + 1))


def loads_limited(
    raw: str,
    *,
    max_chars: int,
    max_depth: int,
    max_kv_pairs: int,
    max_list_items: int,
) -> Any:
    if not isinstance(raw, str):
        raise ValidationError("raw JSON must be str")
    if len(raw) > max_chars:
        raise BudgetExceededError(f"JSON payload too large: {len(raw)} > {max_chars}")
    value = json.loads(raw)
    _walk_iterative(
        value,
        max_depth=max_depth,
        max_kv_pairs=max_kv_pairs,
        max_list_items=max_list_items,
    )
    return value


def dumps_canonical(value: Any) -> str:
    """Stable canonical JSON for auditing/hashing."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def to_jsonable(value: Any) -> Any:
    """Best-effort conversion to JSON-serializable primitives.

    Intended for CLI/debug output only (do not use for audit hashing).
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return to_jsonable(asdict(value))
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            out[str(k)] = to_jsonable(v)
        return out
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        items = [to_jsonable(v) for v in value]
        try:
            return sorted(items)
        except Exception:
            return sorted(items, key=lambda x: repr(x))
    return str(value)
