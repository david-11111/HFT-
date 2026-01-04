from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
import json

from .errors import ValidationError


def _require_int(name: str, value: int, *, min_value: int, max_value: int) -> int:
    if not isinstance(value, int):
        raise ValidationError(f"{name} must be int, got {type(value).__name__}")
    if value < min_value or value > max_value:
        raise ValidationError(f"{name} out of range: {value} not in [{min_value}, {max_value}]")
    return value


def _require_float(name: str, value: float, *, min_value: float, max_value: float) -> float:
    if not isinstance(value, (float, int)):
        raise ValidationError(f"{name} must be float, got {type(value).__name__}")
    value = float(value)
    if value < min_value or value > max_value:
        raise ValidationError(f"{name} out of range: {value} not in [{min_value}, {max_value}]")
    return value


def dataclass_dict(obj) -> dict:
    """Return a shallow dict for a slots dataclass (no __dict__ required)."""
    return {f.name: getattr(obj, f.name) for f in fields(obj)}


@dataclass(frozen=True, slots=True)
class ContextBudgets:
    max_messages: int = 60
    max_chars_total: int = 24_000
    max_chars_per_message: int = 6_000
    summary_target_chars: int = 2_400

    def validate(self) -> None:
        _require_int("max_messages", self.max_messages, min_value=1, max_value=10_000)
        _require_int("max_chars_total", self.max_chars_total, min_value=100, max_value=5_000_000)
        _require_int(
            "max_chars_per_message", self.max_chars_per_message, min_value=20, max_value=1_000_000
        )
        _require_int(
            "summary_target_chars", self.summary_target_chars, min_value=50, max_value=500_000
        )
        if self.max_chars_per_message > self.max_chars_total:
            raise ValidationError("max_chars_per_message must be <= max_chars_total")


@dataclass(frozen=True, slots=True)
class SafetyLimits:
    max_json_chars: int = 2_000_000
    max_json_depth: int = 60
    max_kv_pairs: int = 80_000
    max_list_items: int = 120_000
    max_text_chars: int = 2_000_000
    max_lines: int = 250_000
    soft_timeout_s: float = 4.0

    def validate(self) -> None:
        _require_int("max_json_chars", self.max_json_chars, min_value=1_000, max_value=50_000_000)
        _require_int("max_json_depth", self.max_json_depth, min_value=5, max_value=1_000)
        _require_int("max_kv_pairs", self.max_kv_pairs, min_value=100, max_value=10_000_000)
        _require_int("max_list_items", self.max_list_items, min_value=100, max_value=10_000_000)
        _require_int("max_text_chars", self.max_text_chars, min_value=1_000, max_value=50_000_000)
        _require_int("max_lines", self.max_lines, min_value=1_000, max_value=10_000_000)
        _require_float("soft_timeout_s", self.soft_timeout_s, min_value=0.01, max_value=600.0)


@dataclass(frozen=True, slots=True)
class QualityRubricWeights:
    clarity: float = 1.0
    completeness: float = 1.0
    correctness: float = 1.0
    safety: float = 1.4
    protocol_compliance: float = 1.0
    context_fit: float = 1.0

    def validate(self) -> None:
        for f in fields(self):
            name = f.name
            value = getattr(self, name)
            _require_float(name, value, min_value=0.0, max_value=10.0)


@dataclass(frozen=True, slots=True)
class StorageConfig:
    enabled: bool = True
    path: str = "metacog_state.sqlite3"

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValidationError("enabled must be bool")
        if not isinstance(self.path, str) or not self.path:
            raise ValidationError("path must be a non-empty str")
        if any(ch in self.path for ch in ["\x00", "\n", "\r"]):
            raise ValidationError("path contains invalid characters")

@dataclass(frozen=True, slots=True)
class AuditConfig:
    enabled: bool = True
    directory: str = "metacog_logs"
    filename: str = "metacog_audit.log"
    max_bytes: int = 2_000_000
    backups: int = 5

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValidationError("enabled must be bool")
        if not isinstance(self.directory, str) or not self.directory:
            raise ValidationError("directory must be non-empty str")
        if not isinstance(self.filename, str) or not self.filename:
            raise ValidationError("filename must be non-empty str")
        if any(ch in self.directory for ch in ["\x00", "\n", "\r"]):
            raise ValidationError("directory contains invalid characters")
        if any(ch in self.filename for ch in ["\x00", "\n", "\r", "/", "\\"]):
            raise ValidationError("filename contains invalid characters")
        _require_int("max_bytes", self.max_bytes, min_value=10_000, max_value=200_000_000)
        _require_int("backups", self.backups, min_value=0, max_value=100)

@dataclass(frozen=True, slots=True)
class MemoryConfig:
    max_items: int = 200
    max_chars: int = 20_000
    default_ttl_s: float | None = 3600.0

    def validate(self) -> None:
        _require_int("max_items", self.max_items, min_value=10, max_value=100_000)
        _require_int("max_chars", self.max_chars, min_value=1_000, max_value=5_000_000)
        if self.default_ttl_s is not None:
            _require_float("default_ttl_s", float(self.default_ttl_s), min_value=1.0, max_value=7 * 24 * 3600)


@dataclass(frozen=True, slots=True)
class MetacogConfig:
    budgets: ContextBudgets = field(default_factory=ContextBudgets)
    safety: SafetyLimits = field(default_factory=SafetyLimits)
    weights: QualityRubricWeights = field(default_factory=QualityRubricWeights)
    storage: StorageConfig = field(default_factory=StorageConfig)
    audit: AuditConfig = field(default_factory=AuditConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    protocol_version: str = "1.0"
    agent_name: str = "metacog"

    def validate(self) -> None:
        self.budgets.validate()
        self.safety.validate()
        self.weights.validate()
        self.storage.validate()
        self.audit.validate()
        self.memory.validate()
        if not isinstance(self.protocol_version, str) or not self.protocol_version:
            raise ValidationError("protocol_version must be non-empty str")
        if not isinstance(self.agent_name, str) or not self.agent_name:
            raise ValidationError("agent_name must be non-empty str")

    @staticmethod
    def load_json(path: str | Path) -> "MetacogConfig":
        p = Path(path)
        raw = p.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValidationError("config JSON root must be object")

        def get_dict(key: str) -> dict:
            v = data.get(key, {})
            if v is None:
                v = {}
            if not isinstance(v, dict):
                raise ValidationError(f"config.{key} must be object")
            return v

        cfg = MetacogConfig(
            budgets=ContextBudgets(**get_dict("budgets")),
            safety=SafetyLimits(**get_dict("safety")),
            weights=QualityRubricWeights(**get_dict("weights")),
            storage=StorageConfig(**get_dict("storage")),
            audit=AuditConfig(**get_dict("audit")),
            memory=MemoryConfig(**get_dict("memory")),
            protocol_version=str(data.get("protocol_version", "1.0")),
            agent_name=str(data.get("agent_name", "metacog")),
        )
        cfg.validate()
        return cfg
