from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any
import os
import platform
import time

from ..errors import ValidationError
from ..util.hashing import sha256_hex
from ..util.safe_json import dumps_canonical
from ..util.text import truncate_end


@dataclass(frozen=True, slots=True)
class EnvironmentSnapshot:
    ts_ms: int
    cwd: str
    user: str
    hostname: str
    platform: dict[str, str]
    python: dict[str, str]
    tz_offset_min: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts_ms": self.ts_ms,
            "cwd": self.cwd,
            "user": self.user,
            "hostname": self.hostname,
            "platform": dict(self.platform),
            "python": dict(self.python),
            "tz_offset_min": self.tz_offset_min,
        }


class EnvironmentSensor:
    """Environment awareness (portable subset)."""

    def snapshot(self) -> EnvironmentSnapshot:
        now = int(time.time() * 1000)
        cwd = str(Path.cwd())
        user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        hostname = platform.node()
        py = {
            "implementation": platform.python_implementation(),
            "version": platform.python_version(),
        }
        pf = {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        }
        # timezone offset in minutes
        try:
            offset = -int(time.timezone / 60)
        except Exception:
            offset = 0
        return EnvironmentSnapshot(
            ts_ms=now,
            cwd=cwd,
            user=user,
            hostname=hostname,
            platform=pf,
            python=py,
            tz_offset_min=offset,
        )


@dataclass(frozen=True, slots=True)
class ContextAwarenessReport:
    env: dict[str, Any]
    history_hint: dict[str, Any]
    realtime: dict[str, Any]
    dimensions: dict[str, Any]


class ContextAwareness:
    """A multi-dimensional context awareness layer.

    Dimensions implemented:
    - time: local time info, time-of-day bucket
    - system: environment snapshot and change hash
    - history: bounded hints derived from recent context summary/messages
    - social: placeholder fields to be provided by integrators (role/tenant), kept empty by default
    """

    def __init__(self) -> None:
        self._env = EnvironmentSensor()
        self._lock = RLock()
        self._last_hash: str = ""
        self._change_count = 0

    def observe(self, *, exported_context: dict[str, Any], working_memory: dict[str, Any]) -> ContextAwarenessReport:
        if not isinstance(exported_context, dict):
            raise ValidationError("exported_context must be dict")
        if not isinstance(working_memory, dict):
            raise ValidationError("working_memory must be dict")

        env = self._env.snapshot()
        env_dict = env.to_dict()

        # Real-time change detection via snapshot hash.
        h = sha256_hex(dumps_canonical(env_dict))
        with self._lock:
            changed = (self._last_hash != "" and self._last_hash != h)
            if changed:
                self._change_count += 1
            self._last_hash = h
            change_count = self._change_count

        realtime = {
            "env_hash": h,
            "env_changed": bool(changed),
            "env_change_count": int(change_count),
        }

        history_hint = self._history_hint(exported_context)
        dimensions = self._dimensions(env)

        # Social dimension reserved for integrators; keep stable schema.
        dimensions["social"] = {
            "user_role": "",
            "tenant": "",
            "channel": "",
        }
        # Include a small memory hint, but keep bounded and safe.
        dimensions["working_memory_hint"] = {
            "count": int(working_memory.get("count", 0)) if isinstance(working_memory.get("count", 0), int) else 0,
            "keys_preview": self._memory_keys_preview(working_memory),
        }

        return ContextAwarenessReport(
            env=env_dict,
            history_hint=history_hint,
            realtime=realtime,
            dimensions=dimensions,
        )

    def _history_hint(self, ctx: dict[str, Any]) -> dict[str, Any]:
        summary = ctx.get("summary", "")
        if not isinstance(summary, str):
            summary = ""
        messages = ctx.get("messages", [])
        last_user = ""
        last_agent = ""
        if isinstance(messages, list):
            for m in reversed(messages[-20:]):
                if not isinstance(m, dict):
                    continue
                role = m.get("role")
                text = m.get("text")
                if role == "user" and isinstance(text, str) and not last_user:
                    last_user = text
                if role == "agent" and isinstance(text, str) and not last_agent:
                    last_agent = text
                if last_user and last_agent:
                    break
        return {
            "summary_preview": truncate_end(summary, max_chars=300),
            "last_user_preview": truncate_end(last_user, max_chars=200),
            "last_agent_preview": truncate_end(last_agent, max_chars=200),
        }

    def _dimensions(self, env: EnvironmentSnapshot) -> dict[str, Any]:
        # time dimension
        lt = time.localtime()
        hour = int(lt.tm_hour)
        bucket = "night"
        if 6 <= hour < 12:
            bucket = "morning"
        elif 12 <= hour < 18:
            bucket = "afternoon"
        elif 18 <= hour < 23:
            bucket = "evening"

        return {
            "time": {
                "local_date": f"{lt.tm_year:04d}-{lt.tm_mon:02d}-{lt.tm_mday:02d}",
                "local_hour": hour,
                "bucket": bucket,
                "tz_offset_min": env.tz_offset_min,
            },
            "system": {
                "cwd": env.cwd,
                "hostname": env.hostname,
                "platform": env.platform,
                "python": env.python,
            },
        }

    def _memory_keys_preview(self, mem: dict[str, Any]) -> list[str]:
        items = mem.get("items")
        if not isinstance(items, list):
            return []
        keys: list[str] = []
        for it in items[:20]:
            if isinstance(it, dict):
                k = it.get("key")
                if isinstance(k, str):
                    keys.append(truncate_end(k, max_chars=60))
        return keys

