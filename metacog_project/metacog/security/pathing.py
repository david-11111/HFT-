from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..errors import ValidationError


@dataclass(frozen=True, slots=True)
class PathPolicy:
    base_dir: Path
    allow_absolute: bool = False
    allow_parent_traversal: bool = False


def normalize_and_validate_path(raw: str, policy: PathPolicy) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ValidationError("path must be non-empty str")
    if any(ch in raw for ch in ["\x00", "\n", "\r"]):
        raise ValidationError("path contains invalid characters")

    p = Path(raw)
    if p.is_absolute() and not policy.allow_absolute:
        raise ValidationError("absolute paths are not allowed")
    combined = (policy.base_dir / p).resolve()
    base = policy.base_dir.resolve()

    if not policy.allow_parent_traversal:
        try:
            combined.relative_to(base)
        except Exception:
            raise ValidationError("path traversal is not allowed") from None
    return combined

