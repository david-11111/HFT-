from __future__ import annotations

import argparse
import json
import urllib.request
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable

from common.authz import Authz
from common.http import HttpError, JsonHandler
from common.ids import now_ns
from common.jsonutil import json_dumps, json_loads


def _set_path(obj: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    cur: Any = obj
    for p in parts[:-1]:
        nxt = cur.get(p)
        if nxt is None or not isinstance(nxt, dict):
            nxt = {}
            cur[p] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _iter_paths(d: Any, prefix: str = "") -> Iterable[str]:
    if not isinstance(d, dict):
        return
    for k, v in d.items():
        p = f"{prefix}.{k}" if prefix else str(k)
        yield p
        if isinstance(v, dict):
            yield from _iter_paths(v, p)


class M2Whitelist:
    def __init__(self) -> None:
        # Explicitly restrict the physical feature store to low-dimensional, physical fields.
        # This prevents hidden high-dimensional embeddings from being "smuggled" in.
        self._allowed_prefixes = (
            "type",
            "dynamics",
            "state.pose",
            "state.vel",
            "state.accel",
            "state.covariance",
            "massProps",
            "colliders",
            "constraints",
            "contacts",
            "uncertainty",
            "provenance",
        )

    def is_allowed(self, dotted_path: str) -> bool:
        return any(dotted_path == p or dotted_path.startswith(p + ".") for p in self._allowed_prefixes)

    def validate_set(self, set_obj: dict[str, Any]) -> None:
        for p in _iter_paths(set_obj):
            if not self.is_allowed(p):
                raise ValueError(f"path not allowed: {p}")
            # Explicitly forbid common high-dimensional hiding spots.
            leaf = p.split(".")[-1].lower()
            if leaf in ("embedding", "features", "logits", "tokens", "pixels"):
                raise ValueError(f"path not allowed: {p}")


@dataclass(frozen=True)
class Snapshot:
    version: int
    time_ns: int
    entities: dict[str, Any]


class M2Store:
    def __init__(self, root: Path):
        self._root = root
        self._snaps = root / "snapshots"
        self._commits = root / "commits.jsonl"
        self._latest = root / "latest.json"
        self._snaps.mkdir(parents=True, exist_ok=True)
        self._root.mkdir(parents=True, exist_ok=True)

        self._version = 0
        self._entities: dict[str, Any] = {}
        self._seen_updates: set[str] = set()

        if self._latest.exists():
            latest = json_loads(self._latest.read_bytes())
            self._version = int(latest.get("version", 0))
            self._entities = dict(latest.get("entities", {}))

        if self._commits.exists():
            for line in self._commits.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json_loads(line.encode("utf-8"))
                    uid = obj.get("update_id")
                    if uid:
                        self._seen_updates.add(str(uid))
                except Exception:
                    continue

    @property
    def version(self) -> int:
        return self._version

    def snapshot_latest(self) -> Snapshot:
        return Snapshot(version=self._version, time_ns=now_ns(), entities=self._entities)

    def snapshot_by_version(self, version: int) -> Snapshot:
        snap_path = self._snaps / f"{version}.json"
        if not snap_path.exists():
            raise FileNotFoundError(str(version))
        obj = json_loads(snap_path.read_bytes())
        return Snapshot(version=int(obj["version"]), time_ns=int(obj["time_ns"]), entities=obj["entities"])

    def commit(
        self,
        *,
        update_id: str,
        writer: str,
        time_ns: int,
        base_version: int,
        entity_deltas: list[dict[str, Any]],
        evidence_ptrs: list[dict[str, Any]],
        rule_ptrs: list[dict[str, Any]] | None,
    ) -> int:
        if update_id in self._seen_updates:
            raise ValueError("update_id already used")
        if base_version != self._version:
            raise RuntimeError("version conflict")

        touched: list[str] = []
        for delta in entity_deltas:
            entity_id = str(delta.get("entity_id", "")).strip()
            if not entity_id:
                raise ValueError("entity_id required")
            set_obj = delta.get("set")
            if not isinstance(set_obj, dict):
                raise ValueError("entity_deltas[*].set must be object")
            ent = self._entities.get(entity_id)
            if ent is None:
                ent = {"entity_id": entity_id}
                self._entities[entity_id] = ent
            for k, v in set_obj.items():
                _set_path(ent, str(k), v)
            touched.append(entity_id)

        commit_rec = {
            "update_id": update_id,
            "writer": writer,
            "time_ns": time_ns,
            "base_version": base_version,
            "new_version": base_version + 1,
            "evidence_ptrs": evidence_ptrs,
            "rule_ptrs": rule_ptrs or [],
            "touched_entities": touched,
        }
        with self._commits.open("ab") as f:
            f.write(json_dumps(commit_rec) + b"\n")

        self._seen_updates.add(update_id)
        self._version += 1
        snap = {"version": self._version, "time_ns": time_ns, "entities": self._entities}
        (self._snaps / f"{self._version}.json").write_bytes(json_dumps(snap))
        self._latest.write_bytes(json_dumps(snap))
        return self._version


def _m1_obs_exists(m1_base: str, obs_id: str, headers: dict[str, str]) -> bool:
    req = urllib.request.Request(url=f"{m1_base}/v1/obs/{obs_id}", method="GET", headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:  # noqa: S310
            return resp.status == 200
    except Exception:
        return False


class M2Handler(JsonHandler):
    def do_GET(self) -> None:  # noqa: N802
        path, _ = self.parse_query(self.path)
        try:
            if path == "/healthz":
                self.write_json(200, {"ok": True, "version": self.server.store.version})
                return

            if path == "/v1/snapshot/latest":
                self.server.authn(self.headers, required_caps=["m2.read_snapshot"])
                snap = self.server.store.snapshot_latest()
                self.write_json(200, {"version": snap.version, "time_ns": snap.time_ns, "entities": snap.entities})
                return

            if path.startswith("/v1/snapshot/"):
                self.server.authn(self.headers, required_caps=["m2.read_snapshot"])
                v = int(path.split("/")[-1])
                snap = self.server.store.snapshot_by_version(v)
                self.write_json(200, {"version": snap.version, "time_ns": snap.time_ns, "entities": snap.entities})
                return

            raise HttpError(404, "not found")
        except HttpError as e:
            self.write_error(e.status, e.message)
        except PermissionError as e:
            self.write_error(403, str(e))
        except FileNotFoundError:
            self.write_error(404, "missing snapshot")
        except Exception as e:  # pragma: no cover
            self.write_error(500, f"internal error: {e}")

    def do_POST(self) -> None:  # noqa: N802
        path, _ = self.parse_query(self.path)
        try:
            if path == "/v1/commit":
                ident = self.server.authn(self.headers, required_caps=["m2.commit_update"])
                _ = ident
                body = self.read_json()
                if not isinstance(body, dict):
                    raise HttpError(400, "bad body")

                update_id = str(body.get("update_id", "")).strip()
                writer = str(body.get("writer", "")).strip()
                time_ns = int(body.get("time_ns", now_ns()))
                base_version = int(body.get("base_version", -1))
                evidence_ptrs = body.get("evidence_ptrs")
                entity_deltas = body.get("entity_deltas")
                rule_ptrs = body.get("rule_ptrs")

                if not update_id:
                    raise HttpError(400, "update_id required")
                if not writer:
                    raise HttpError(400, "writer required")
                if not isinstance(evidence_ptrs, list) or len(evidence_ptrs) == 0:
                    raise HttpError(400, "evidence_ptrs must be non-empty list")
                if not isinstance(entity_deltas, list) or len(entity_deltas) == 0:
                    raise HttpError(400, "entity_deltas must be non-empty list")
                if rule_ptrs is not None and not isinstance(rule_ptrs, list):
                    raise HttpError(400, "rule_ptrs must be list")

                # Evidence integrity gate: all obs_id must exist in M1
                m1_headers = self.server.m1_headers()
                for ev in evidence_ptrs:
                    obs_id = str((ev or {}).get("obs_id", "")).strip()
                    if not obs_id:
                        raise HttpError(400, "evidence_ptrs[*].obs_id required")
                    if not _m1_obs_exists(self.server.m1_base, obs_id, headers=m1_headers):
                        raise HttpError(412, f"obs_id not found in M1: {obs_id}")

                # Field whitelist gate
                for delta in entity_deltas:
                    set_obj = (delta or {}).get("set")
                    if not isinstance(set_obj, dict):
                        raise HttpError(400, "entity_deltas[*].set must be object")
                    try:
                        self.server.whitelist.validate_set(set_obj)
                    except ValueError as e:
                        raise HttpError(400, str(e)) from e

                try:
                    new_version = self.server.store.commit(
                        update_id=update_id,
                        writer=writer,
                        time_ns=time_ns,
                        base_version=base_version,
                        entity_deltas=entity_deltas,
                        evidence_ptrs=evidence_ptrs,
                        rule_ptrs=rule_ptrs,
                    )
                except RuntimeError:
                    raise HttpError(409, "version conflict")
                self.write_json(200, {"new_version": new_version})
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


class M2Server(ThreadingHTTPServer):
    def __init__(self, addr: tuple[str, int], authz: Authz, store: M2Store, secrets: dict, m1_base: str):
        super().__init__(addr, M2Handler)
        self._authz = authz
        self.store = store
        self._secrets = secrets
        self.whitelist = M2Whitelist()
        self.m1_base = m1_base.rstrip("/")

    def authn(self, headers: Any, required_caps: list[str]):
        module_id = headers.get("X-Module-Id", "")
        token = headers.get("X-Auth", "")
        ident = self._authz.authenticate(module_id=module_id, token=token)
        Authz.require(ident, required_caps)
        return ident

    def m1_headers(self) -> dict[str, str]:
        # M2 performs integrity checks against M1 using its own service identity.
        module_id = "m2_world"
        secret = self._secrets["modules"][module_id]["secret"]
        token = Authz.issue_token(secret=secret, module_id=module_id)
        return {"X-Module-Id": module_id, "X-Auth": token}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=50053)
    ap.add_argument("--data", default="data/m2")
    ap.add_argument("--m1", required=True, help="e.g. http://127.0.0.1:50052")
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--caps", default="config/capabilities.json")
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    authz = Authz(secrets_path=Path(args.secrets), capabilities_path=Path(args.caps))
    store = M2Store(root=Path(args.data))
    server = M2Server((args.host, args.port), authz=authz, store=store, secrets=secrets, m1_base=args.m1)
    print(f"M2WorldService listening on http://{args.host}:{args.port} (M1={args.m1})")
    server.serve_forever()


if __name__ == '__main__':
    main()
