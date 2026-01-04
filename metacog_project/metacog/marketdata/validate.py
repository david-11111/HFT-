from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
import csv

from ..errors import ValidationError
from .contracts import contract_spec_for_instrument, product_code_from_instrument_id
from .tick_csv import (
    Tick,
    TickDelta,
    compute_delta,
    tick_from_row,
    validate_estimated_trade_price,
    validate_tick_multiple,
)


@dataclass(slots=True)
class ValidationCounters:
    ticks: int = 0
    resets: int = 0
    trades: int = 0  # dV>0 and not reset
    tick_multiple_fail: int = 0
    price_far_from_last: int = 0
    price_outside_limits: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "ticks": int(self.ticks),
            "resets": int(self.resets),
            "trades": int(self.trades),
            "tick_multiple_fail": int(self.tick_multiple_fail),
            "price_far_from_last": int(self.price_far_from_last),
            "price_outside_limits": int(self.price_outside_limits),
        }


def _matches_any(text: str, patterns: list[str]) -> bool:
    if not patterns:
        return True
    t = text.lower()
    return any(p.lower() in t for p in patterns if isinstance(p, str) and p)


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


def validate_tick_file(
    path: Path,
    *,
    max_rows: int = 0,
    max_rel_error_to_last: float = 0.01,
    sample_limit: int = 0,
) -> dict[str, Any]:
    """Validate one tick CSV file and return a bounded report."""
    if not isinstance(sample_limit, int) or sample_limit < 0:
        raise ValidationError("sample_limit must be int>=0")

    counters = ValidationCounters()
    samples: list[dict[str, Any]] = []

    prev: Tick | None = None
    spec = None
    product = ""

    for row in iter_tick_rows(path, max_rows=max_rows):
        t = tick_from_row(row)
        if not product:
            product = product_code_from_instrument_id(t.instrument_id)
        if spec is None:
            spec = contract_spec_for_instrument(t.instrument_id)
        d = compute_delta(prev, t, spec=spec)
        prev = t
        counters.ticks += 1

        if d.reset:
            counters.resets += 1
            continue
        if d.d_volume <= 0:
            continue
        counters.trades += 1

        fails_price = validate_estimated_trade_price(t, d, max_rel_error_to_last=max_rel_error_to_last)
        fails_tick = validate_tick_multiple(t, d, spec=spec)
        if fails_tick:
            counters.tick_multiple_fail += 1
        if "est_trade_price_far_from_last" in fails_price:
            counters.price_far_from_last += 1
        if "est_trade_price_above_upper_limit" in fails_price or "est_trade_price_below_lower_limit" in fails_price:
            counters.price_outside_limits += 1

        if sample_limit and (fails_price or fails_tick) and len(samples) < sample_limit:
            samples.append(
                {
                    "time": f"{t.update_time}.{t.update_millisec:03d}",
                    "instrument": t.instrument_id,
                    "dV": int(d.d_volume),
                    "est_price": d.est_trade_price,
                    "last": float(t.last_price),
                    "fails": (fails_price + fails_tick)[:10],
                }
            )

    return {
        "file": str(path),
        "product": product,
        "instrument": prev.instrument_id if prev else "",
        "counters": counters.to_dict(),
        "samples": samples,
    }


def validate_tick_dir(
    directory: str | Path,
    *,
    instrument_filters: list[str] | None = None,
    max_files: int = 100,
    max_rows_per_file: int = 0,
    max_rel_error_to_last: float = 0.01,
    samples_per_file: int = 0,
) -> dict[str, Any]:
    """Scan a directory of tick CSVs and return an aggregate JSON report (bounded)."""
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

    filters = list(instrument_filters or [])

    files = [p for p in root.rglob("*.csv") if p.is_file()]
    files.sort()
    selected = []
    for p in files:
        if _matches_any(p.name, filters):
            selected.append(p)
        if len(selected) >= max_files:
            break

    by_product: dict[str, ValidationCounters] = {}
    by_instrument: dict[str, ValidationCounters] = {}
    file_reports: list[dict[str, Any]] = []

    for p in selected:
        rep = validate_tick_file(
            p,
            max_rows=max_rows_per_file,
            max_rel_error_to_last=max_rel_error_to_last,
            sample_limit=samples_per_file,
        )
        file_reports.append(rep)
        product = str(rep.get("product", ""))
        instrument = str(rep.get("instrument", ""))
        c = rep.get("counters", {})
        vc = ValidationCounters(
            ticks=int(c.get("ticks", 0)),
            resets=int(c.get("resets", 0)),
            trades=int(c.get("trades", 0)),
            tick_multiple_fail=int(c.get("tick_multiple_fail", 0)),
            price_far_from_last=int(c.get("price_far_from_last", 0)),
            price_outside_limits=int(c.get("price_outside_limits", 0)),
        )
        if product:
            agg = by_product.get(product) or ValidationCounters()
            agg.ticks += vc.ticks
            agg.resets += vc.resets
            agg.trades += vc.trades
            agg.tick_multiple_fail += vc.tick_multiple_fail
            agg.price_far_from_last += vc.price_far_from_last
            agg.price_outside_limits += vc.price_outside_limits
            by_product[product] = agg
        if instrument:
            agg2 = by_instrument.get(instrument) or ValidationCounters()
            agg2.ticks += vc.ticks
            agg2.resets += vc.resets
            agg2.trades += vc.trades
            agg2.tick_multiple_fail += vc.tick_multiple_fail
            agg2.price_far_from_last += vc.price_far_from_last
            agg2.price_outside_limits += vc.price_outside_limits
            by_instrument[instrument] = agg2

    return {
        "directory": str(root),
        "filters": filters,
        "files_scanned": len(file_reports),
        "by_product": {k: v.to_dict() for k, v in sorted(by_product.items())},
        "by_instrument": {k: v.to_dict() for k, v in sorted(by_instrument.items())},
        "files": file_reports[: min(len(file_reports), 50)],
    }

