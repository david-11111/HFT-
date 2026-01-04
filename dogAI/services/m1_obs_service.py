from __future__ import annotations

import argparse
import json
import urllib.request
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from common.authz import Authz
from common.http import HttpError, JsonHandler
from common.ids import new_id
from common.jsonutil import json_dumps, json_loads


@dataclass(frozen=True)
class ObsIndexItem:
    obs_id: str
    time_ns: int
    type: str
    trace_id: str


class M1Store:
    def __init__(self, root: Path):
        self._obs = root / "obs"
        self._index = root / "index.jsonl"
        self._obs.mkdir(parents=True, exist_ok=True)
        self._index.parent.mkdir(parents=True, exist_ok=True)

        self._items: list[ObsIndexItem] = []
        if self._index.exists():
            for line in self._index.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                obj = json_loads(line.encode("utf-8"))
                self._items.append(
                    ObsIndexItem(
                        obs_id=obj["obs_id"],
                        time_ns=int(obj["time_ns"]),
                        type=obj["type"],
                        trace_id=obj["trace_id"],
                    )
                )

    def append(self, obs: dict[str, Any]) -> str:
        obs_id = obs.get("obs_id") or new_id()
        obs["obs_id"] = obs_id
        obs_path = self._obs / f"{obs_id}.json"
        if obs_path.exists():
            raise ValueError("obs_id already exists")
        obs_path.write_bytes(json_dumps(obs))
        item = ObsIndexItem(
            obs_id=obs_id,
            time_ns=int(obs.get("time_ns", 0)),
            type=str(obs.get("type", "")),
            trace_id=str(obs.get("evidence", {}).get("trace_id", "")),
        )
        with self._index.open("ab") as f:
            f.write(json_dumps(item.__dict__) + b"\n")
        self._items.append(item)
        return obs_id

    def get(self, obs_id: str) -> dict[str, Any]:
        obs_path = self._obs / f"{obs_id}.json"
        if not obs_path.exists():
            raise FileNotFoundError(obs_id)
        return json_loads(obs_path.read_bytes())

    def list_after_time(self, after_time_ns: int) -> list[ObsIndexItem]:
        return [it for it in self._items if it.time_ns > after_time_ns]


def _m0_trace_exists(m0_base: str, trace_id: str, headers: dict[str, str]) -> bool:
    req = urllib.request.Request(url=f"{m0_base}/v1/raw/{trace_id}", method="HEAD", headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:  # noqa: S310
            return resp.status == 200
    except Exception:
        return False


class M1Handler(JsonHandler):
    def do_GET(self) -> None:  # noqa: N802
        path, query = self.parse_query(self.path)
        try:
            if path == "/healthz":
                self.write_json(200, {"ok": True})
                return

            if path == "/v1/obs_index":
                self.server.authn(self.headers, required_caps=["m1.read_obs"])
                after_time_ns = int(query.get("after_time_ns", "0"))
                items = self.server.store.list_after_time(after_time_ns)
                self.write_json(200, {"items": [it.__dict__ for it in items]})
                return

            if path.startswith("/v1/obs/"):
                self.server.authn(self.headers, required_caps=["m1.read_obs"])
                obs_id = path.split("/")[-1]
                self.write_json(200, self.server.store.get(obs_id))
                return

            raise HttpError(404, "not found")
        except HttpError as e:
            self.write_error(e.status, e.message)
        except PermissionError as e:
            self.write_error(403, str(e))
        except FileNotFoundError:
            self.write_error(404, "missing obs_id")
        except Exception as e:  # pragma: no cover
            self.write_error(500, f"internal error: {e}")

    def do_POST(self) -> None:  # noqa: N802
        path, _ = self.parse_query(self.path)
        try:
            if path == "/v1/obs":
                ident = self.server.authn(self.headers, required_caps=["m1.append_obs"])
                body = self.read_json()
                if not isinstance(body, dict):
                    raise HttpError(400, "bad body")
                evidence = body.get("evidence") or {}
                trace_id = evidence.get("trace_id", "")
                if not trace_id:
                    raise HttpError(400, "evidence.trace_id required")
                if not body.get("model_version"):
                    raise HttpError(400, "model_version required")

                m0_headers = self.server.m0_headers_for_module(ident.module_id)
                if not _m0_trace_exists(self.server.m0_base, trace_id, headers=m0_headers):
                    raise HttpError(412, "trace_id not found in M0")

                obs_id = self.server.store.append(body)
                self.write_json(200, {"obs_id": obs_id})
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


class M1Server(ThreadingHTTPServer):
    def __init__(self, addr: tuple[str, int], authz: Authz, store: M1Store, m0_base: str, secrets: dict):
        super().__init__(addr, M1Handler)
        self._authz = authz
        self.store = store
        self.m0_base = m0_base.rstrip("/")
        self._secrets = secrets

    def authn(self, headers: Any, required_caps: list[str]):
        module_id = headers.get("X-Module-Id", "")
        token = headers.get("X-Auth", "")
        ident = self._authz.authenticate(module_id=module_id, token=token)
        Authz.require(ident, required_caps)
        return ident

    def m0_headers_for_module(self, module_id: str) -> dict[str, str]:
        secret = self._secrets["modules"][module_id]["secret"]
        token = Authz.issue_token(secret=secret, module_id=module_id)
        return {"X-Module-Id": module_id, "X-Auth": token}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=50052)
    ap.add_argument("--data", default="data/m1")
    ap.add_argument("--m0", required=True)
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--caps", default="config/capabilities.json")
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    authz = Authz(secrets_path=Path(args.secrets), capabilities_path=Path(args.caps))
    store = M1Store(root=Path(args.data))
    server = M1Server((args.host, args.port), authz=authz, store=store, m0_base=args.m0, secrets=secrets)
    print(f"M1ObsService listening on http://{args.host}:{args.port} (M0={args.m0})")
    server.serve_forever()


if __name__ == "__main__":
    main()

