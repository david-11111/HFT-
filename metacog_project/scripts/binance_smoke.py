from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


def _eprint(msg: str) -> None:
    sys.stderr.write(msg + "\n")


def _mask(s: str, *, keep: int = 4) -> str:
    if not s:
        return ""
    if len(s) <= keep:
        return "*" * len(s)
    return "*" * (len(s) - keep) + s[-keep:]


def _read_env(name: str) -> str:
    v = os.environ.get(name, "")
    return v.strip() if isinstance(v, str) else ""


@dataclass(frozen=True, slots=True)
class HttpResp:
    status: int
    body: str

    def json(self) -> Any:
        return json.loads(self.body)


def _http_get(url: str, *, headers: dict[str, str] | None = None, timeout_s: float = 15.0) -> HttpResp:
    req = urllib.request.Request(url, method="GET")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=float(timeout_s)) as r:  # nosec B310
            raw = r.read()
            body = raw.decode("utf-8", errors="replace")
            return HttpResp(status=int(getattr(r, "status", 200)), body=body)
    except urllib.error.HTTPError as e:
        raw = e.read()
        body = raw.decode("utf-8", errors="replace")
        return HttpResp(status=int(e.code), body=body)


def _signed_query(params: dict[str, Any], api_secret: str) -> str:
    base = urllib.parse.urlencode(params, doseq=True)
    sig = hmac.new(api_secret.encode("utf-8"), base.encode("utf-8"), hashlib.sha256).hexdigest()
    return base + "&signature=" + sig


def _binance_base(*, market: str, env: str) -> str:
    market = market.lower().strip()
    env = env.lower().strip()
    if market not in ("spot", "futures"):
        raise SystemExit("market must be spot|futures")
    if env not in ("testnet", "real"):
        raise SystemExit("env must be testnet|real")

    if market == "spot":
        return "https://testnet.binance.vision" if env == "testnet" else "https://api.binance.com"
    return "https://testnet.binancefuture.com" if env == "testnet" else "https://fapi.binance.com"


def _public_endpoints(base: str, *, market: str) -> tuple[str, str]:
    market = market.lower().strip()
    if market == "spot":
        return (base + "/api/v3/ping", base + "/api/v3/time")
    return (base + "/fapi/v1/ping", base + "/fapi/v1/time")


def _account_endpoint(base: str, *, market: str) -> str:
    market = market.lower().strip()
    if market == "spot":
        return base + "/api/v3/account"
    return base + "/fapi/v2/account"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Binance API smoke test (safe, no secrets printed)")
    p.add_argument("--market", choices=["spot", "futures"], default="spot")
    p.add_argument("--env", choices=["testnet", "real"], default="testnet")
    p.add_argument("--timeout", type=float, default=15.0)
    p.add_argument("--recv-window", type=int, default=5000)
    p.add_argument("--private", action="store_true", help="Also call signed account endpoint (requires keys)")
    args = p.parse_args(argv)

    base = _binance_base(market=str(args.market), env=str(args.env))
    ping_url, time_url = _public_endpoints(base, market=str(args.market))

    _eprint(f"[binance] market={args.market} env={args.env} base={base}")

    r_ping = _http_get(ping_url, timeout_s=float(args.timeout))
    _eprint(f"[binance] ping status={r_ping.status}")
    if r_ping.status >= 400:
        _eprint(r_ping.body[:2000])
        return 2

    r_time = _http_get(time_url, timeout_s=float(args.timeout))
    _eprint(f"[binance] time status={r_time.status}")
    if r_time.status >= 400:
        _eprint(r_time.body[:2000])
        return 2
    try:
        server_time = r_time.json()
        _eprint(f"[binance] server_time={server_time}")
    except Exception:
        _eprint("[binance] time response was not JSON")
        _eprint(r_time.body[:2000])
        return 2

    if not bool(args.private):
        return 0

    api_key = _read_env("BINANCE_API_KEY")
    api_secret = _read_env("BINANCE_API_SECRET")
    if not api_key or not api_secret:
        _eprint("[binance] missing BINANCE_API_KEY/BINANCE_API_SECRET (skipping private check)")
        return 3

    _eprint(f"[binance] using api_key={_mask(api_key)} api_secret={_mask(api_secret)}")
    params = {
        "timestamp": int(time.time() * 1000),
        "recvWindow": int(args.recv_window),
    }
    qs = _signed_query(params, api_secret)
    url = _account_endpoint(base, market=str(args.market)) + "?" + qs
    r_acc = _http_get(url, headers={"X-MBX-APIKEY": api_key}, timeout_s=float(args.timeout))
    _eprint(f"[binance] account status={r_acc.status}")
    if r_acc.status >= 400:
        _eprint(r_acc.body[:2000])
        return 4

    try:
        obj = json.loads(r_acc.body)
    except Exception:
        _eprint("[binance] account response was not JSON")
        _eprint(r_acc.body[:2000])
        return 4

    # Print only high-level keys (avoid dumping balances / sensitive detail by default).
    if isinstance(obj, dict):
        _eprint(f"[binance] account keys={sorted(list(obj.keys()))[:50]}")
    else:
        _eprint(f"[binance] account type={type(obj).__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
