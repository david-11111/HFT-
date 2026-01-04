from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
import threading
import time

from ..config import AuditConfig
from ..errors import ValidationError
from ..util.safe_json import dumps_canonical
from .redaction import Redactor


class AuditLogger:
    """Structured audit logger (JSON lines) with rotation and redaction."""

    def __init__(self, cfg: AuditConfig, *, redactor: Redactor | None = None) -> None:
        cfg.validate()
        self._cfg = cfg
        self._redactor = redactor or Redactor()
        self._lock = threading.RLock()
        self._logger = logging.getLogger("metacog.audit")
        self._logger.setLevel(logging.INFO)
        self._configured = False

    def _ensure_configured(self) -> None:
        with self._lock:
            if self._configured:
                return
            if not self._cfg.enabled:
                self._configured = True
                return
            log_dir = Path(self._cfg.directory)
            log_dir.mkdir(parents=True, exist_ok=True)
            path = log_dir / self._cfg.filename

            handler = RotatingFileHandler(
                str(path),
                maxBytes=self._cfg.max_bytes,
                backupCount=self._cfg.backups,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
            # Avoid duplicate emission from root handlers.
            self._logger.propagate = False
            self._configured = True

    def log_event(
        self,
        event_type: str,
        *,
        trace_id: str = "",
        level: str = "info",
        data: dict[str, Any] | None = None,
    ) -> None:
        if not isinstance(event_type, str) or not event_type or len(event_type) > 80:
            raise ValidationError("event_type must be non-empty str len<=80")
        if not isinstance(trace_id, str):
            raise ValidationError("trace_id must be str")
        if level not in ("debug", "info", "warning", "error"):
            raise ValidationError("level must be debug|info|warning|error")
        if data is not None and not isinstance(data, dict):
            raise ValidationError("data must be dict or None")

        self._ensure_configured()
        if not self._cfg.enabled:
            return

        payload = {
            "ts_ms": int(time.time() * 1000),
            "event": event_type,
            "trace_id": trace_id,
            "data": self._redactor.redact(data or {}),
        }
        line = dumps_canonical(payload)
        if level == "debug":
            self._logger.debug(line)
        elif level == "warning":
            self._logger.warning(line)
        elif level == "error":
            self._logger.error(line)
        else:
            self._logger.info(line)


class NullAuditLogger(AuditLogger):
    def __init__(self) -> None:
        super().__init__(AuditConfig(enabled=False))

