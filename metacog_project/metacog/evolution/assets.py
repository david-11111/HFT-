from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import time

from ..errors import ValidationError
from ..util.safe_json import dumps_canonical, loads_limited
from ..storage.sqlite_store import SQLiteStore


def _sha256_file(path: Path, *, max_bytes: int = 2_000_000) -> str:
    if not isinstance(path, Path):
        raise ValidationError("path must be Path")
    if not path.exists() or not path.is_file():
        return ""
    h = hashlib.sha256()
    n = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(64 * 1024)
            if not chunk:
                break
            n += len(chunk)
            if n > max_bytes:
                return ""
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True, slots=True)
class CapabilityAsset:
    kind: str
    name: str
    version: str
    paths: list[str]
    enabled: bool = True

    def validate(self) -> None:
        if self.kind not in ("parser", "certificate", "verifier", "regression", "policy", "report", "misc"):
            raise ValidationError("invalid asset kind")
        if not isinstance(self.name, str) or not self.name:
            raise ValidationError("asset name must be non-empty str")
        if not isinstance(self.version, str) or not self.version:
            raise ValidationError("asset version must be non-empty str")
        if not isinstance(self.paths, list) or not all(isinstance(p, str) for p in self.paths):
            raise ValidationError("paths must be list[str]")
        if len(self.paths) > 100:
            raise ValidationError("too many paths")
        if not isinstance(self.enabled, bool):
            raise ValidationError("enabled must be bool")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "kind": self.kind,
            "name": self.name,
            "version": self.version,
            "paths": self.paths[:100],
            "enabled": self.enabled,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "CapabilityAsset":
        if not isinstance(d, dict):
            raise ValidationError("asset must be dict")
        asset = CapabilityAsset(
            kind=str(d.get("kind", "")),
            name=str(d.get("name", "")),
            version=str(d.get("version", "")),
            paths=[p for p in (d.get("paths", []) or []) if isinstance(p, str)][:100],
            enabled=bool(d.get("enabled", True)),
        )
        asset.validate()
        return asset


class AssetRegistry:
    """Versionable capability assets (manifest + hashes) for auditability and rollback."""

    _KEY = "evolution.assets.manifest.v1"

    def __init__(self, root: str | Path, store: SQLiteStore | None) -> None:
        self._root = Path(root)
        self._store = store
        self._assets: list[CapabilityAsset] = []
        self._load()
        if not self._assets:
            self._assets = self._default_assets()
            self._persist(notes="init_defaults")

    def snapshot(self) -> dict[str, Any]:
        rows = []
        for a in self._assets:
            a.validate()
            hashes: dict[str, str] = {}
            for p in a.paths:
                try:
                    fp = (self._root / p).resolve()
                except Exception:
                    continue
                # Ensure within root.
                if self._root.resolve() not in fp.parents and fp != self._root.resolve():
                    continue
                h = _sha256_file(fp)
                if h:
                    hashes[p] = h
            rows.append({**a.to_dict(), "sha256": hashes})
        return {"ts_ms": int(time.time() * 1000), "assets": rows}

    def list_assets(self) -> list[CapabilityAsset]:
        return list(self._assets)

    def set_enabled(self, *, name: str, enabled: bool) -> None:
        if not isinstance(name, str) or not name:
            raise ValidationError("name must be non-empty str")
        if not isinstance(enabled, bool):
            raise ValidationError("enabled must be bool")
        updated = False
        assets = []
        for a in self._assets:
            if a.name == name:
                assets.append(CapabilityAsset(kind=a.kind, name=a.name, version=a.version, paths=a.paths, enabled=enabled))
                updated = True
            else:
                assets.append(a)
        if not updated:
            raise ValidationError("asset not found")
        self._assets = assets
        self._persist(notes=f"set_enabled:{name}={enabled}")

    def _default_assets(self) -> list[CapabilityAsset]:
        return [
            CapabilityAsset(
                kind="parser",
                name="math_word_problems",
                version="1",
                paths=["metacog/math/word_problems.py"],
                enabled=True,
            ),
            CapabilityAsset(
                kind="certificate",
                name="math_certificates",
                version="1",
                paths=["metacog/math/certificate.py"],
                enabled=True,
            ),
            CapabilityAsset(
                kind="parser",
                name="math_solver_router",
                version="1",
                paths=["metacog/math/solver.py"],
                enabled=True,
            ),
            CapabilityAsset(
                kind="verifier",
                name="verifier_suite",
                version="1",
                paths=["metacog/evolution/verifiers.py"],
                enabled=True,
            ),
            CapabilityAsset(
                kind="regression",
                name="regression_suite",
                version="1",
                paths=["metacog/evolution/regression.py"],
                enabled=True,
            ),
            CapabilityAsset(kind="policy", name="policy_registry", version="1", paths=["metacog/evolution/registry.py"], enabled=True),
        ]

    def _load(self) -> None:
        if not self._store:
            return
        try:
            self._store.open()
            raw = self._store.get(self._KEY)
        except Exception:
            return
        if not raw:
            return
        try:
            data = loads_limited(raw, max_chars=500_000, max_depth=30, max_kv_pairs=30_000, max_list_items=30_000)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        assets_raw = data.get("assets", [])
        if not isinstance(assets_raw, list):
            return
        assets: list[CapabilityAsset] = []
        for item in assets_raw[:200]:
            if isinstance(item, dict):
                try:
                    assets.append(CapabilityAsset.from_dict(item))
                except Exception:
                    continue
        self._assets = assets

    def _persist(self, *, notes: str) -> None:
        if not self._store:
            return
        if not isinstance(notes, str):
            raise ValidationError("notes must be str")
        payload = dumps_canonical({"version": 1, "notes": notes[:500], "assets": [a.to_dict() for a in self._assets]})
        if len(payload) > 800_000:
            raise ValidationError("asset manifest too large")
        self._store.open()
        self._store.put(self._KEY, payload, updated_at_ms=int(time.time() * 1000))

