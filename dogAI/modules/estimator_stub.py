from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

from common.authz import Authz
from common.ids import new_id, now_ns
from common.jsonutil import json_dumps


def get_json(url: str, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(url=url, method="GET", headers=headers)  # noqa: S310
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def post_json(url: str, headers: dict[str, str], body: dict) -> dict:
    data = json_dumps(body)
    req = urllib.request.Request(
        url=url,
        method="POST",
        data=data,
        headers={**headers, "Content-Type": "application/json"},
    )  # noqa: S310
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--m1", required=True)
    ap.add_argument("--m2", required=True)
    ap.add_argument("--module", default="estimator")
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--max_obs", type=int, default=1)
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    secret = secrets["modules"][args.module]["secret"]
    token = Authz.issue_token(secret=secret, module_id=args.module)
    headers = {"X-Module-Id": args.module, "X-Auth": token}

    # pick latest observations
    idx = get_json(f"{args.m1.rstrip('/')}/v1/obs_index?after_time_ns=0", headers=headers)
    items = idx.get("items", [])[: args.max_obs]
    if not items:
        raise SystemExit("no observations in M1")

    snap = get_json(f"{args.m2.rstrip('/')}/v1/snapshot/latest", headers=headers)
    base_version = int(snap.get("version", 0))

    evidence_ptrs = [{"obs_id": it["obs_id"], "weight": 1.0} for it in items]
    update = {
        "update_id": new_id(),
        "writer": "estimator_stub",
        "time_ns": now_ns(),
        "base_version": base_version,
        "evidence_ptrs": evidence_ptrs,
        "entity_deltas": [
            {
                "entity_id": "sound_source_1",
                "set": {
                    "type": "sound_source",
                    "dynamics": "kinematic",
                    "state.pose": {"p": {"x": 0, "y": 0, "z": 0}, "q": {"x": 0, "y": 0, "z": 0, "w": 1}},
                    "state.vel": {"linear": {"x": 0, "y": 0, "z": 0}, "angular": {"x": 0, "y": 0, "z": 0}},
                    "provenance.last_obs_id": items[0]["obs_id"],
                },
            }
        ],
    }
    res = post_json(f"{args.m2.rstrip('/')}/v1/commit", headers=headers, body=update)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

