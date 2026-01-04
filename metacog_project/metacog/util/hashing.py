from __future__ import annotations

import hashlib


def sha256_hex(data: str) -> str:
    h = hashlib.sha256()
    h.update(data.encode("utf-8"))
    return h.hexdigest()

