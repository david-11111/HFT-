from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class Identity:
    module_id: str
    capabilities: frozenset[str]


class Authz:
    def __init__(self, secrets_path: Path, capabilities_path: Path, max_skew_sec: int = 60):
        self._secrets = _load_json(secrets_path)["modules"]
        self._caps = _load_json(capabilities_path)["modules"]
        self._max_skew_sec = max_skew_sec

    def authenticate(self, module_id: str, token: str) -> Identity:
        if module_id not in self._secrets or module_id not in self._caps:
            raise PermissionError("unknown module")

        parts = token.split(":")
        if len(parts) != 3:
            raise PermissionError("bad token format")

        token_module, ts_str, sig_hex = parts
        if token_module != module_id:
            raise PermissionError("module mismatch")

        try:
            ts = int(ts_str)
        except ValueError as e:
            raise PermissionError("bad timestamp") from e

        now = int(time.time())
        if abs(now - ts) > self._max_skew_sec:
            raise PermissionError("token expired")

        secret = self._secrets[module_id]["secret"].encode("utf-8")
        msg = f"{module_id}|{ts}".encode("utf-8")
        expected = hmac.new(secret, msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig_hex):
            raise PermissionError("bad signature")

        return Identity(module_id=module_id, capabilities=frozenset(self._caps[module_id]))

    @staticmethod
    def issue_token(secret: str, module_id: str, ts: int | None = None) -> str:
        if ts is None:
            ts = int(time.time())
        msg = f"{module_id}|{ts}".encode("utf-8")
        sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
        return f"{module_id}:{ts}:{sig}"

    @staticmethod
    def require(identity: Identity, required: Iterable[str]) -> None:
        missing = [cap for cap in required if cap not in identity.capabilities]
        if missing:
            raise PermissionError(f"missing capability: {', '.join(missing)}")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

