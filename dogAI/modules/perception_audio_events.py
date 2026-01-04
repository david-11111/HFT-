from __future__ import annotations

import argparse
import json
import math
import struct
import time
import urllib.request
from pathlib import Path

from common.authz import Authz
from common.ids import new_id
from common.jsonutil import b64_decode, json_dumps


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


def rms_int16(pcm: bytes) -> float:
    if not pcm:
        return 0.0
    n = len(pcm) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack("<" + "h" * n, pcm[: n * 2])
    acc = 0.0
    for s in samples:
        x = s / 32768.0
        acc += x * x
    return math.sqrt(acc / n)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--m0", required=True, help="e.g. http://127.0.0.1:50051")
    ap.add_argument("--m1", required=True, help="e.g. http://127.0.0.1:50052")
    ap.add_argument("--module", default="perception")
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--poll_ms", type=int, default=100)
    ap.add_argument("--energy_threshold", type=float, default=0.15)
    ap.add_argument("--max_items", type=int, default=0, help="process N raw items then exit (0=run forever)")
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    secret = secrets["modules"][args.module]["secret"]
    token = Authz.issue_token(secret=secret, module_id=args.module)
    headers = {"X-Module-Id": args.module, "X-Auth": token}

    after_seq = -1
    processed = 0
    while True:
        idx = get_json(f"{args.m0.rstrip('/')}/v1/raw_index?after_seq={after_seq}", headers=headers)
        items = idx.get("items", [])
        for it in items:
            trace_id = it["trace_id"]
            seq = int(it["seq"])

            rec = get_json(f"{args.m0.rstrip('/')}/v1/raw/{trace_id}", headers=headers)
            trace = rec["trace"]
            pcm = b64_decode(rec["payload_b64"])

            r = rms_int16(pcm)
            dbfs = 20.0 * math.log10(max(1e-9, r))
            chunk_ms = int(trace.get("capture_params", {}).get("chunk_ms", 0))

            obs_energy = {
                "obs_id": new_id(),
                "time_ns": int(trace.get("host_rx_ts_ns", 0)),
                "type": "audio_energy",
                "measurement": {"rms": r, "dbfs": dbfs, "chunk_ms": chunk_ms},
                "score": 0.9,
                "model_version": "energy_v0",
                "evidence": {"trace_id": trace_id},
            }
            post_json(f"{args.m1.rstrip('/')}/v1/obs", headers=headers, body=obs_energy)

            if r >= args.energy_threshold:
                obs_impact = {
                    "obs_id": new_id(),
                    "time_ns": int(trace.get("host_rx_ts_ns", 0)),
                    "type": "impact_event",
                    "measurement": {"rms": r, "threshold": args.energy_threshold, "seq": seq},
                    "score": 0.7,
                    "model_version": "impact_v0",
                    "evidence": {"trace_id": trace_id},
                }
                post_json(f"{args.m1.rstrip('/')}/v1/obs", headers=headers, body=obs_impact)

            after_seq = max(after_seq, seq)
            processed += 1
            if args.max_items > 0 and processed >= args.max_items:
                return

        time.sleep(args.poll_ms / 1000.0)


if __name__ == "__main__":
    main()
