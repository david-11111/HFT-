from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import time
import urllib.parse
import urllib.request

from ...errors import BudgetExceededError, ValidationError
from ...util.safe_json import loads_limited
from .base import SourceFetchResult, validate_task_dict


def _norm_host(host: str) -> str:
    host = host.strip().lower()
    if not host:
        return ""
    # Disallow credentials and ports in allowlist entries.
    if "@" in host or "/" in host or ":" in host:
        return ""
    return host


@dataclass(frozen=True, slots=True)
class HttpSourceConfig:
    url: str
    allow_hosts: list[str]
    bearer_token: str | None = None
    timeout_s: float = 2.0
    max_bytes: int = 250_000
    max_tasks: int = 30

    def validate(self) -> None:
        if not isinstance(self.url, str) or not self.url.strip():
            raise ValidationError("url must be non-empty str")
        u = urllib.parse.urlparse(self.url)
        if u.scheme not in ("https", "http"):
            raise ValidationError("url scheme must be http/https")
        if not u.netloc:
            raise ValidationError("url must include host")
        if not isinstance(self.allow_hosts, list) or not all(isinstance(h, str) for h in self.allow_hosts):
            raise ValidationError("allow_hosts must be list[str]")
        if not self.allow_hosts:
            raise ValidationError("allow_hosts must be non-empty")
        ah = [_norm_host(h) for h in self.allow_hosts]
        if any(not x for x in ah):
            raise ValidationError("allow_hosts contains invalid entries")
        if not isinstance(self.timeout_s, (float, int)) or float(self.timeout_s) <= 0 or float(self.timeout_s) > 10.0:
            raise ValidationError("timeout_s out of range")
        if not isinstance(self.max_bytes, int) or self.max_bytes <= 0 or self.max_bytes > 2_000_000:
            raise ValidationError("max_bytes out of range")
        if not isinstance(self.max_tasks, int) or self.max_tasks <= 0 or self.max_tasks > 200:
            raise ValidationError("max_tasks out of range")
        if self.bearer_token is not None and not isinstance(self.bearer_token, str):
            raise ValidationError("bearer_token must be str|None")
        if isinstance(self.bearer_token, str) and len(self.bearer_token) > 4096:
            raise ValidationError("bearer_token too long")


class HttpTaskSource:
    name = "http"

    def __init__(self, cfg: HttpSourceConfig, *, user_agent: str = "metacog/1") -> None:
        cfg.validate()
        if not isinstance(user_agent, str) or not user_agent:
            raise ValidationError("user_agent must be non-empty str")
        self._cfg = cfg
        self._ua = user_agent[:200]

    def fetch_tasks(self) -> SourceFetchResult:
        cfg = self._cfg
        try:
            u = urllib.parse.urlparse(cfg.url)
        except Exception as e:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes=f"bad_url:{type(e).__name__}", tasks=[])

        host = (u.hostname or "").lower()
        allowed = {_norm_host(h) for h in cfg.allow_hosts}
        if host not in allowed:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes="host_not_allowed", tasks=[])

        req = urllib.request.Request(cfg.url, method="GET", headers={"User-Agent": self._ua, "Accept": "application/json"})
        if cfg.bearer_token:
            req.add_header("Authorization", f"Bearer {cfg.bearer_token}")

        try:
            with urllib.request.urlopen(req, timeout=float(cfg.timeout_s)) as resp:
                # Cap by content-length if present.
                clen = resp.headers.get("Content-Length")
                if clen:
                    try:
                        n = int(clen)
                        if n > cfg.max_bytes:
                            return SourceFetchResult(
                                ok=False,
                                fetched=0,
                                accepted=0,
                                rejected=0,
                                notes="http_response_too_large",
                                tasks=[],
                            )
                    except ValueError:
                        pass
                raw = resp.read(cfg.max_bytes + 1)
        except BudgetExceededError:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes="http_response_too_large", tasks=[])
        except Exception as e:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes=f"fetch_failed:{type(e).__name__}", tasks=[])

        if len(raw) > cfg.max_bytes:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes="http_response_too_large", tasks=[])
        try:
            text = raw.decode("utf-8")
        except Exception:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes="decode_failed", tasks=[])

        # Expected schema: {"tasks":[{"prompt":"...", "tags":[...]}, ...]}
        try:
            data = loads_limited(text, max_chars=cfg.max_bytes, max_depth=30, max_kv_pairs=20_000, max_list_items=50_000)
        except Exception as e:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes=f"json_invalid:{type(e).__name__}", tasks=[])

        tasks_raw: list[Any] = []
        if isinstance(data, dict) and isinstance(data.get("tasks"), list):
            tasks_raw = data["tasks"]
        elif isinstance(data, list):
            tasks_raw = data
        elif isinstance(data, dict) and isinstance(data.get("title"), str) and str(data.get("title")).strip():
            # Allow common demo endpoints to act as a single task.
            tasks_raw = [{"prompt": str(data.get("title")).strip(), "tags": ["demo:title"]}]
        else:
            return SourceFetchResult(ok=False, fetched=0, accepted=0, rejected=0, notes="json_schema_mismatch", tasks=[])

        fetched = 0
        accepted = 0
        rejected = 0
        tasks: list[dict[str, Any]] = []
        for item in tasks_raw[: cfg.max_tasks]:
            if not isinstance(item, dict):
                rejected += 1
                continue
            # Mapping fallback: accept {"title": "..."} as a task prompt for demo endpoints.
            if "prompt" not in item and isinstance(item.get("title"), str) and str(item.get("title")).strip():
                item = {"prompt": str(item.get("title")).strip(), "tags": item.get("tags", ["demo:title"])}
            fetched += 1
            ok, reason = validate_task_dict(item)
            if not ok:
                rejected += 1
                continue
            prompt = str(item.get("prompt", "")).strip()
            tags = item.get("tags", [])
            if tags is None:
                tags = []
            tasks.append({"prompt": prompt, "tags": [t.strip()[:64] for t in tags if isinstance(t, str) and t.strip()][:32]})
            accepted += 1

        return SourceFetchResult(
            ok=True,
            fetched=fetched,
            accepted=accepted,
            rejected=rejected,
            notes="ok",
            tasks=tasks,
        )
