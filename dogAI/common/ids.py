from __future__ import annotations

import time
import uuid


def new_id() -> str:
    return uuid.uuid4().hex


def now_ns() -> int:
    return time.time_ns()

