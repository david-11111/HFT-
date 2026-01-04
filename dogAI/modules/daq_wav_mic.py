from __future__ import annotations

import argparse
import json
import time
import urllib.request
import wave
from pathlib import Path

from common.authz import Authz
from common.ids import new_id, now_ns
from common.jsonutil import b64_encode, json_dumps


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
    ap.add_argument("--m0", required=True, help="e.g. http://127.0.0.1:50051")
    ap.add_argument("--wav", required=True)
    ap.add_argument("--module", default="daq_mic")
    ap.add_argument("--secrets", default="config/secrets.json")
    ap.add_argument("--chunk_ms", type=int, default=20)
    args = ap.parse_args()

    secrets = json.loads(Path(args.secrets).read_text(encoding="utf-8"))
    secret = secrets["modules"][args.module]["secret"]
    token = Authz.issue_token(secret=secret, module_id=args.module)
    headers = {"X-Module-Id": args.module, "X-Auth": token}

    wav_path = Path(args.wav)
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        if sampwidth != 2:
            raise SystemExit("WAV sample width must be 16-bit PCM (2 bytes)")

        frames_per_chunk = int(sr * args.chunk_ms / 1000)
        seq = 0
        while True:
            pcm = wf.readframes(frames_per_chunk)
            if not pcm:
                break

            trace_id = new_id()
            trace = {
                "trace_id": trace_id,
                "device_uid": f"wav:{wav_path.name}",
                "host_id": "local",
                "bus_path": {"bus": "WAV", "path": str(wav_path)},
                "driver": {"name": "wavfile", "version": "0"},
                "fw_version": "n/a",
                "clock": {"domain": "host_monotonic", "sync_mode": "none"},
                "seq": seq,
                "hw_ts_ns": None,
                "host_rx_ts_ns": now_ns(),
                "capture_params": {"sample_rate_hz": sr, "channels": channels, "chunk_ms": args.chunk_ms},
            }

            body = {"trace": trace, "payload_b64": b64_encode(pcm)}
            post_json(f"{args.m0.rstrip('/')}/v1/raw", headers=headers, body=body)

            seq += 1
            time.sleep(args.chunk_ms / 1000.0)


if __name__ == "__main__":
    main()

