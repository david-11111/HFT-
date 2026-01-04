from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal
import csv
import math

from ..errors import ValidationError
from ..marketmaking.fees import FeeModel
from .contracts import contract_spec_for_instrument, product_code_from_instrument_id
from .tick_csv import Tick, compute_delta, tick_from_row
from .validate_fee import load_fee_config_json


Side = Literal["buy", "sell", "unknown"]


def _matches_any(text: str, patterns: list[str]) -> bool:
    if not patterns:
        return True
    t = text.lower()
    return any(p.lower() in t for p in patterns if isinstance(p, str) and p)


def _parse_time_s(update_time: str, update_millisec: int) -> float:
    if not isinstance(update_time, str) or not update_time:
        raise ValidationError("update_time must be non-empty str")
    try:
        hh, mm, ss = update_time.split(":")
        base = int(hh) * 3600 + int(mm) * 60 + int(ss)
        ms = int(update_millisec)
    except Exception as e:
        raise ValidationError(f"invalid update_time: {type(e).__name__}") from e
    if ms < 0 or ms > 999:
        raise ValidationError("update_millisec out of range")
    return float(base) + float(ms) / 1000.0


def iter_tick_rows(path: Path, *, max_rows: int = 0) -> Iterable[dict[str, Any]]:
    if not isinstance(path, Path):
        raise ValidationError("path must be Path")
    if not path.exists() or not path.is_file():
        raise ValidationError("csv file not found")
    if not isinstance(max_rows, int) or max_rows < 0:
        raise ValidationError("max_rows must be int>=0")
    with path.open("r", encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        n = 0
        for row in r:
            yield row
            n += 1
            if max_rows and n >= max_rows:
                return


def _mid(t: Tick) -> float | None:
    b = float(t.bid_price1)
    a = float(t.ask_price1)
    if b > 0 and a > 0 and a >= b:
        return (a + b) / 2.0
    return None


def _imbalance(t: Tick) -> float | None:
    bv = int(t.bid_volume1)
    av = int(t.ask_volume1)
    denom = bv + av
    if denom <= 0:
        return None
    return (bv - av) / float(denom)


def _bucket_imb(x: float | None) -> str:
    if x is None or not isinstance(x, (float, int)) or math.isnan(float(x)):
        return "na"
    v = float(x)
    if v <= -0.5:
        return "[-1,-0.5]"
    if v <= -0.2:
        return "(-0.5,-0.2]"
    if v <= 0.2:
        return "(-0.2,0.2]"
    if v <= 0.5:
        return "(0.2,0.5]"
    return "(0.5,1]"


def _bucket_vol(v_ticks_ewma: float | None) -> str:
    if v_ticks_ewma is None or not isinstance(v_ticks_ewma, (float, int)) or math.isnan(float(v_ticks_ewma)):
        return "na"
    v = float(v_ticks_ewma)
    if v <= 0.5:
        return "[0,0.5]"
    if v <= 1.0:
        return "(0.5,1]"
    if v <= 2.0:
        return "(1,2]"
    if v <= 4.0:
        return "(2,4]"
    return "(4,inf)"


def _bucket_spread(spread_ticks: int | None) -> str:
    if spread_ticks is None:
        return "na"
    s = int(spread_ticks)
    if s <= 0:
        return "0"
    if s == 1:
        return "1"
    if s == 2:
        return "2"
    if s == 3:
        return "3"
    if s <= 5:
        return "4-5"
    return "6+"


def classify_aggressor_side(est_trade_price: float, t: Tick, *, tol: float) -> Side:
    """Infer aggressor side from est_trade_price vs L1 quote. Maker is opposite side."""
    p = float(est_trade_price)
    b = float(t.bid_price1)
    a = float(t.ask_price1)
    if b <= 0 or a <= 0 or a < b:
        return "unknown"
    if abs(p - a) <= float(tol):
        return "buy"
    if abs(p - b) <= float(tol):
        return "sell"
    # If trade happens inside, we can't know. If outside, treat as buy/sell by comparing to mid.
    m = (a + b) / 2.0
    if p > m + float(tol):
        return "buy"
    if p < m - float(tol):
        return "sell"
    return "unknown"


@dataclass(slots=True)
class EdgeCounters:
    ticks: int = 0
    resets: int = 0
    trades: int = 0
    classified: int = 0
    settled: int = 0
    missing_mid: int = 0
    missing_future_mid: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "ticks": int(self.ticks),
            "resets": int(self.resets),
            "trades": int(self.trades),
            "classified": int(self.classified),
            "settled": int(self.settled),
            "missing_mid": int(self.missing_mid),
            "missing_future_mid": int(self.missing_future_mid),
        }


@dataclass(slots=True)
class EdgeBucketAgg:
    n: int = 0
    volume: int = 0
    pnl_ticks_sum: float = 0.0
    pnl_ccy_sum: float = 0.0

    def add(self, *, lots: int, pnl_ticks: float, pnl_ccy: float) -> None:
        self.n += 1
        self.volume += int(lots)
        self.pnl_ticks_sum += float(pnl_ticks) * int(lots)
        self.pnl_ccy_sum += float(pnl_ccy) * int(lots)

    def to_dict(self) -> dict[str, float | int]:
        avg_ticks = (self.pnl_ticks_sum / float(self.volume)) if self.volume else None
        avg_ccy = (self.pnl_ccy_sum / float(self.volume)) if self.volume else None
        return {"events": int(self.n), "volume": int(self.volume), "avg_pnl_ticks_per_lot": avg_ticks, "avg_pnl_ccy_per_lot": avg_ccy}


@dataclass(frozen=True, slots=True)
class PendingFill:
    settle_time_s: float
    maker_side: Literal["buy", "sell"]
    fill_price: float
    lots: int
    spread_bucket: str
    imb_bucket: str
    vol_bucket: str


def analyze_edge_file(
    path: Path,
    *,
    tau_s: float = 1.0,
    max_rows: int = 0,
    ewma_alpha: float = 0.2,
    fee_model: FeeModel | None = None,
) -> dict[str, Any]:
    if not isinstance(tau_s, (float, int)) or float(tau_s) <= 0:
        raise ValidationError("tau_s must be positive float")
    if not isinstance(ewma_alpha, (float, int)) or not (0.0 < float(ewma_alpha) <= 1.0):
        raise ValidationError("ewma_alpha must be in (0,1]")

    counters = EdgeCounters()
    product = ""
    instrument = ""
    pending: list[PendingFill] = []
    buckets: dict[str, EdgeBucketAgg] = {}

    prev: Tick | None = None
    prev_mid: float | None = None
    vol_ewma_ticks: float | None = None
    spec = None

    def _get_bucket(key: str) -> EdgeBucketAgg:
        agg = buckets.get(key)
        if agg is None:
            agg = EdgeBucketAgg()
            buckets[key] = agg
        return agg

    for row in iter_tick_rows(path, max_rows=max_rows):
        t = tick_from_row(row)
        if not product:
            product = product_code_from_instrument_id(t.instrument_id)
            instrument = t.instrument_id
            spec = contract_spec_for_instrument(t.instrument_id)
        assert spec is not None

        ts = _parse_time_s(t.update_time, t.update_millisec)
        m = _mid(t)
        if m is None:
            counters.missing_mid += 1

        # Settle pending fills when possible.
        if m is not None:
            i = 0
            while i < len(pending):
                pf = pending[i]
                if ts + 1e-9 < pf.settle_time_s:
                    break
                # Settle now using current mid as m(t0+tau).
                if spec.tick_size is None or float(spec.tick_size) <= 0:
                    tick_size = 1.0
                else:
                    tick_size = float(spec.tick_size)
                fill = float(pf.fill_price)
                mid_f = float(m)
                if pf.maker_side == "buy":
                    pnl_price = mid_f - fill
                else:
                    pnl_price = fill - mid_f
                pnl_ticks = pnl_price / tick_size
                pnl_ccy_per_lot = pnl_price * float(spec.multiplier)
                if fee_model is not None:
                    pnl_ccy_per_lot -= fee_model.net_fee_per_lot(price=fill, spec=spec)
                key = f"spread={pf.spread_bucket}|imb={pf.imb_bucket}|vol={pf.vol_bucket}"
                _get_bucket(key).add(lots=int(pf.lots), pnl_ticks=float(pnl_ticks), pnl_ccy=float(pnl_ccy_per_lot))
                counters.settled += 1
                i += 1
            if i:
                pending = pending[i:]

        d = compute_delta(prev, t, spec=spec)
        prev = t
        counters.ticks += 1

        if d.reset:
            counters.resets += 1
            prev_mid = m
            continue
        if d.d_volume <= 0 or d.est_trade_price is None or float(d.est_trade_price) <= 0:
            prev_mid = m
            continue

        counters.trades += 1

        if prev_mid is not None and m is not None and spec.tick_size:
            dm_ticks = abs(float(m) - float(prev_mid)) / float(spec.tick_size)
            vol_ewma_ticks = dm_ticks if vol_ewma_ticks is None else (float(ewma_alpha) * dm_ticks + (1.0 - float(ewma_alpha)) * float(vol_ewma_ticks))
        prev_mid = m

        # Classify aggressor side; maker is the opposite.
        tol = float(spec.tick_size) / 2.0 if spec.tick_size else 0.0
        aggr = classify_aggressor_side(float(d.est_trade_price), t, tol=tol)
        if aggr == "unknown":
            continue
        counters.classified += 1
        maker_side: Literal["buy", "sell"] = "sell" if aggr == "buy" else "buy"

        spread_ticks = None
        if spec.tick_size and float(t.ask_price1) > 0 and float(t.bid_price1) > 0:
            spread_ticks = int(round((float(t.ask_price1) - float(t.bid_price1)) / float(spec.tick_size)))

        pf = PendingFill(
            settle_time_s=float(ts) + float(tau_s),
            maker_side=maker_side,
            fill_price=float(d.est_trade_price),
            lots=int(d.d_volume),
            spread_bucket=_bucket_spread(spread_ticks),
            imb_bucket=_bucket_imb(_imbalance(t)),
            vol_bucket=_bucket_vol(vol_ewma_ticks),
        )
        pending.append(pf)

    # If there are leftover pending fills, they can't be settled.
    counters.missing_future_mid += len(pending)

    return {
        "file": str(path),
        "product": product,
        "instrument": instrument,
        "tau_s": float(tau_s),
        "counters": counters.to_dict(),
        "buckets": {k: v.to_dict() for k, v in sorted(buckets.items())},
    }


def analyze_edge_dir(
    directory: str | Path,
    *,
    instrument_filters: list[str] | None = None,
    max_files: int = 20,
    max_rows_per_file: int = 0,
    tau_s: float = 1.0,
    ewma_alpha: float = 0.2,
    fee_config_path: str | Path | None = None,
) -> dict[str, Any]:
    if isinstance(directory, str):
        root = Path(directory)
    elif isinstance(directory, Path):
        root = directory
    else:
        raise ValidationError("directory must be str|Path")
    if not root.exists() or not root.is_dir():
        raise ValidationError("directory not found")
    if not isinstance(max_files, int) or max_files <= 0 or max_files > 10_000:
        raise ValidationError("max_files out of range")
    if not isinstance(max_rows_per_file, int) or max_rows_per_file < 0:
        raise ValidationError("max_rows_per_file must be int>=0")

    fee_models_by_product: dict[str, FeeModel] = {}
    if fee_config_path:
        cfg = load_fee_config_json(fee_config_path)
        fee_models_by_product = {k: v.model for k, v in cfg.items()}

    filters = list(instrument_filters or [])
    files = [p for p in root.rglob("*.csv") if p.is_file()]
    files.sort()

    selected: list[Path] = []
    for p in files:
        if _matches_any(p.name, filters):
            selected.append(p)
        if len(selected) >= max_files:
            break

    by_product: dict[str, EdgeCounters] = {}
    by_product_buckets: dict[str, dict[str, EdgeBucketAgg]] = {}
    file_reports: list[dict[str, Any]] = []

    for p in selected:
        # Product is inferred from first row; fee_model is chosen accordingly by analyzing report.
        rep = analyze_edge_file(p, tau_s=tau_s, max_rows=max_rows_per_file, ewma_alpha=ewma_alpha, fee_model=None)
        product = str(rep.get("product", "")).upper()
        fee_model = fee_models_by_product.get(product)
        if fee_model is not None:
            rep = analyze_edge_file(p, tau_s=tau_s, max_rows=max_rows_per_file, ewma_alpha=ewma_alpha, fee_model=fee_model)

        file_reports.append({k: rep.get(k) for k in ("file", "product", "instrument", "tau_s", "counters")})

        c = rep.get("counters", {}) or {}
        ec = EdgeCounters(
            ticks=int(c.get("ticks", 0)),
            resets=int(c.get("resets", 0)),
            trades=int(c.get("trades", 0)),
            classified=int(c.get("classified", 0)),
            settled=int(c.get("settled", 0)),
            missing_mid=int(c.get("missing_mid", 0)),
            missing_future_mid=int(c.get("missing_future_mid", 0)),
        )
        agg = by_product.get(product) or EdgeCounters()
        agg.ticks += ec.ticks
        agg.resets += ec.resets
        agg.trades += ec.trades
        agg.classified += ec.classified
        agg.settled += ec.settled
        agg.missing_mid += ec.missing_mid
        agg.missing_future_mid += ec.missing_future_mid
        by_product[product] = agg

        pb = by_product_buckets.get(product) or {}
        for k, v in (rep.get("buckets") or {}).items():
            if not isinstance(v, dict):
                continue
            lots = int(v.get("volume", 0))
            avg_ticks = v.get("avg_pnl_ticks_per_lot", None)
            avg_ccy = v.get("avg_pnl_ccy_per_lot", None)
            if lots <= 0 or avg_ticks is None or avg_ccy is None:
                continue
            # Convert back to sums by multiplying.
            bb = pb.get(k)
            if bb is None:
                bb = EdgeBucketAgg()
                pb[k] = bb
            bb.add(lots=lots, pnl_ticks=float(avg_ticks), pnl_ccy=float(avg_ccy))
        by_product_buckets[product] = pb

    return {
        "directory": str(root),
        "filters": filters,
        "tau_s": float(tau_s),
        "fee_config_path": str(fee_config_path) if fee_config_path else "",
        "files_scanned": len(file_reports),
        "by_product": {k: by_product[k].to_dict() for k in sorted(by_product)},
        "by_product_buckets": {p: {k: v.to_dict() for k, v in sorted(b.items())} for p, b in sorted(by_product_buckets.items())},
        "files": file_reports[: min(len(file_reports), 50)],
    }
