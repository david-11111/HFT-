from __future__ import annotations

import argparse
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from common.authz import Authz
from common.http import HttpError, JsonHandler
from common.ids import now_ns
from common.jsonutil import b64_decode, b64_encode, json_dumps, json_loads


@dataclass(frozen=True)
class RawIndexItem:
    trace_id: str
    seq: int
    host_rx_ts_ns: int


class M0Store:
    def __init__(self, root: Path):
        self._headers = root / "headers"
        self._payloads = root / "payloads"
        self._index = root / "index.jsonl"
        self._headers.mkdir(parents=True, exist_ok=True)
        self._payloads.mkdir(parents=True, exist_ok=True)
        self._index.parent.mkdir(parents=True, exist_ok=True)

        self._items: list[RawIndexItem] = []
        if self._index.exists():
            for line in self._index.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                obj = json_loads(line.encode("utf-8"))
                self._items.append(
                    RawIndexItem(trace_id=obj["trace_id"], seq=int(obj["seq"]), host_rx_ts_ns=int(obj["host_rx_ts_ns"]))
                )

    def exists(self, trace_id: str) -> bool:
        return (self._headers / f"{trace_id}.json").exists() and (self._payloads / f"{trace_id}.bin").exists()

    def append(self, trace: dict[str, Any], payload: bytes) -> None:
        trace_id = trace.get("trace_id")
        if not trace_id:
            raise ValueError("trace.trace_id required")
        if self.exists(trace_id):
            raise ValueError("trace_id already exists")

        (self._headers / f"{trace_id}.json").write_bytes(json_dumps(trace))
        (self._payloads / f"{trace_id}.bin").write_bytes(payload)
        item = RawIndexItem(
            trace_id=trace_id,
            seq=int(trace.get("seq", 0)),
            host_rx_ts_ns=int(trace.get("host_rx_ts_ns", now_ns())),
        )
        with self._index.open("ab") as f:
            f.write(json_dumps({"trace_id": item.trace_id, "seq": item.seq, "host_rx_ts_ns": item.host_rx_ts_ns}) + b"\n")
        self._items.append(item)

    def get(self, trace_id: str) -> tuple[dict[str, Any], bytes]:
        header_path = self._headers / f"{trace_id}.json"
        payload_path = self._payloads / f"{trace_id}.bin"
        if not header_path.exists() or not payload_path.exists():
            raise FileNotFoundError(trace_id)
        return json_loads(header_path.read_bytes()), payload_path.read_bytes()

    def list_after_seq(self, after_seq: int) -> list[RawIndexItem]:
        return [it for it in self._items if it.seq > after_seq]


class M0Handler(JsonHandler):
    def do_GET(self) -> None:  # noqa: N802
        path, query = self.parse_query(self.path)
        try:
            if path == "/healthz":
                self.write_json(200, {"ok": True})
                return

            if path == "/v1/raw_index":
                self.server.authn(self.headers, required_caps=["m0.read_index"])
                after_seq = int(query.get("after_seq", "0"))
                items = self.server.store.list_after_seq(after_seq)
                self.write_json(200, {"items": [it.__dict__ for it in items]})
                return

            if path.startswith("/v1/raw/"):
                self.server.authn(self.headers, required_caps=["m0.read_raw"])
                trace_id = path.split("/")[-1]
                trace, payload = self.server.store.get(trace_id)
                self.write_json(200, {"trace": trace, "payload_b64": b64_encode(payload)})
                return

            raise HttpError(404, "not found")
        except HttpError as e:
            self.write_error(e.status, e.message)
        except PermissionError as e:
            self.write_error(403, str(e))
        except FileNotFoundError:
            self.write_error(404, "missing trace_id")
        except Exception as e:  # pragma: no cover
            self.write_error(500, f"internal error: {e}")

    def do_HEAD(self) -> None:  # noqa: N802
        path, _ = self.parse_query(self.path)
        try:
            if path.startswith("/v1/raw/"):
                self.server.authn(self.headers, required_caps=["m0.read_raw"])
                trace_id = path.split("/")[-1]
                self.send_response(200 if self.server.store.exists(trace_id) else 404)
                self.end_headers()
                return
            self.send_response(404)
            self.end_headers()
        except PermissionError:
            self.send_response(403)
            self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        path, _ = self.parse_query(self.path)
        try:
            if path == "/v1/raw":
                self.server.authn(self.headers, required_caps=["m0.append_raw"])
                body = self.read_json()
                trace = body.get("trace")
                payload_b64 = body.get("payload_b64")
                if not isinstance(trace, dict) or not isinstance(payload_b64, str):
                    raise HttpError(400, "trace and payload_b64 required")
                payload = b64_decode(payload_b64)
                self.server.store.append(trace=trace, payload=payload)
                self.write_json(200, {"trace_id": trace["trace_id"]})
                return
            raise HttpError(404, "not found")
        except HttpError as e:
            self.write_error(e.status, e.message)
        except PermissionError as e:
            self.write_error(403, str(e))
        except ValueError as e:
            self.write_error(400, str(e))
        except Exception as e:  # pragma: no cover
            self.write_error(500, f"internal error: {e}")


class M0Server(ThreadingHTTPServer):
    def __init__(self, addr: tuple[str, int], authz: Authz, store: M0Store):
        super().__init__(addr, M0Handler)
        self._authz = authz
        self.store = store

    def authn(self, headers: Any, required_caps: list[str]):
        module_id = headers.get("X-Module-Id", "")
        token = headers.get("X-Auth", "")
        ident = self._authz.authenticate(module_id=module_id, token=token)
        Authz.require(ident, required_caps)
        return ident


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=50051)
    ap.add_argument("--data", default="data/m0")
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--caps", default="config/capabilities.json")
    args = ap.parse_args()

    authz = Authz(secrets_path=Path(args.secrets), capabilities_path=Path(args.caps))
    store = M0Store(root=Path(args.data))
    server = M0Server((args.host, args.port), authz=authz, store=store)
    print(f"M0RawService listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()

