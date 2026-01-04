from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from typing import Any

from common.jsonutil import json_dumps


@dataclass(frozen=True)
class HttpError(Exception):
    status: int
    message: str


class JsonHandler(BaseHTTPRequestHandler):
    server_version = "dogAI/phase1"

    def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover
        return

    def read_json(self) -> Any:
        length = int(self.headers.get("Content-Length", "0"))
        data = self.rfile.read(length) if length else b""
        if not data:
            raise HttpError(400, "empty body")
        try:
            return json.loads(data.decode("utf-8"))
        except json.JSONDecodeError as e:
            raise HttpError(400, "bad json") from e

    def write_json(self, status: int, payload: Any) -> None:
        body = json_dumps(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def write_error(self, status: int, message: str) -> None:
        self.write_json(status, {"error": message})

    @staticmethod
    def parse_query(path: str) -> tuple[str, dict[str, str]]:
        parsed = urllib.parse.urlparse(path)
        return parsed.path, {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}

