from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

from common.authz import Authz


def get_json(url: str, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(url=url, method="GET", headers=headers)  # noqa: S310
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--m0", required=True)
    ap.add_argument("--m1", required=True)
    ap.add_argument("--obs", required=True)
    ap.add_argument("--module", default="audit")
    ap.add_argument("--secrets", default="config/secrets.json")
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    secret = secrets["modules"][args.module]["secret"]
    token = Authz.issue_token(secret=secret, module_id=args.module)
    headers = {"X-Module-Id": args.module, "X-Auth": token}

    obs = get_json(f"{args.m1.rstrip('/')}/v1/obs/{args.obs}", headers=headers)
    trace_id = obs.get("evidence", {}).get("trace_id")
    raw = get_json(f"{args.m0.rstrip('/')}/v1/raw/{trace_id}", headers=headers)
    print(json.dumps({"observation": obs, "trace": raw["trace"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

