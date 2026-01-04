from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
import csv
import json
import random

from ..errors import ValidationError
from ..marketmaking.fees import FeeModel, FeeRule, RebateRule
from .contracts import ContractSpec, contract_spec_for_instrument, product_code_from_instrument_id
from .tick_csv import Tick, TickDelta, compute_delta, tick_from_row


@dataclass(frozen=True, slots=True)
class FeeConfigEntry:
    product: str
    model: FeeModel
    fee_per_lot: float | None = None  # optional configured constant net fee per lot


def _as_float(x: Any, *, name: str) -> float:
    if not isinstance(x, (float, int)):
        raise ValidationError(f"{name} must be float")
    return float(x)


def _parse_fee_rule(obj: Any) -> FeeRule:
    if not isinstance(obj, dict):
        raise ValidationError("fee rule must be object")
    return FeeRule(mode=str(obj.get("mode", "")), value=_as_float(obj.get("value", None), name="fee.value"))


def _parse_rebate_rule(obj: Any) -> RebateRule:
    if obj is None:
        return RebateRule(mode="none", value=0.0)
    if not isinstance(obj, dict):
        raise ValidationError("rebate rule must be object")
    return RebateRule(mode=str(obj.get("mode", "none")), value=_as_float(obj.get("value", 0.0), name="rebate.value"))


def _parse_entry(product: str, obj: Any) -> FeeConfigEntry:
    if not isinstance(product, str) or not product:
        raise ValidationError("product code must be non-empty str")
    if not isinstance(obj, dict):
        raise ValidationError("fee config entry must be object")
    if "fee" not in obj:
        raise ValidationError("fee config entry missing fee")
    model = FeeModel(fee=_parse_fee_rule(obj.get("fee")), rebate=_parse_rebate_rule(obj.get("rebate")))
    fee_per_lot = obj.get("fee_per_lot", None)
    fee_per_lot2 = None if fee_per_lot is None else _as_float(fee_per_lot, name="fee_per_lot")
    return FeeConfigEntry(product=str(product).upper(), model=model, fee_per_lot=fee_per_lot2)


def load_fee_config_json(path: str | Path) -> dict[str, FeeConfigEntry]:
    if isinstance(path, str):
        p = Path(path) if path else Path()
    elif isinstance(path, Path):
        p = path
    else:
        raise ValidationError("path must be str|Path")
    if not p.exists() or not p.is_file():
        raise ValidationError("fee config file not found")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise ValidationError(f"invalid fee config json: {type(e).__name__}") from e

    if not isinstance(raw, dict):
        raise ValidationError("fee config json must be object")

    products = raw.get("products", raw)
    if not isinstance(products, dict):
        raise ValidationError("fee config products must be object")

    out: dict[str, FeeConfigEntry] = {}
    for k, v in products.items():
        entry = _parse_entry(str(k), v)
        entry.model.validate()
        if entry.fee_per_lot is not None and not isinstance(entry.fee_per_lot, (float, int)):
            raise ValidationError("fee_per_lot must be float")
        out[entry.product] = entry
    return out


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


@dataclass(slots=True)
class FeeValidationCounters:
    ticks: int = 0
    resets: int = 0
    trades: int = 0  # dV>0 and not reset
    missing_fee_config: int = 0
    missing_est_price: int = 0
    fee_per_lot_mismatch: int = 0
    rebate_ratio_mismatch: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "ticks": int(self.ticks),
            "resets": int(self.resets),
            "trades": int(self.trades),
            "missing_fee_config": int(self.missing_fee_config),
            "missing_est_price": int(self.missing_est_price),
            "fee_per_lot_mismatch": int(self.fee_per_lot_mismatch),
            "rebate_ratio_mismatch": int(self.rebate_ratio_mismatch),
        }


@dataclass(slots=True)
class FeeTotals:
    volume: int = 0
    gross_fee: float = 0.0
    rebate: float = 0.0
    net_fee: float = 0.0

    def to_dict(self) -> dict[str, float | int]:
        return {
            "volume": int(self.volume),
            "gross_fee": float(self.gross_fee),
            "rebate": float(self.rebate),
            "net_fee": float(self.net_fee),
        }


def validate_fee_file(
    path: Path,
    *,
    fee_config: dict[str, FeeConfigEntry],
    max_rows: int = 0,
    fee_per_lot_tol: float = 0.01,
    rebate_ratio_tol: float = 0.02,
    sample_limit: int = 0,
    price_sample_limit: int = 0,
) -> dict[str, Any]:
    if not isinstance(sample_limit, int) or sample_limit < 0:
        raise ValidationError("sample_limit must be int>=0")
    if not isinstance(price_sample_limit, int) or price_sample_limit < 0:
        raise ValidationError("price_sample_limit must be int>=0")
    if not isinstance(fee_per_lot_tol, (float, int)) or float(fee_per_lot_tol) < 0:
        raise ValidationError("fee_per_lot_tol must be float>=0")
    if not isinstance(rebate_ratio_tol, (float, int)) or float(rebate_ratio_tol) < 0:
        raise ValidationError("rebate_ratio_tol must be float>=0")

    counters = FeeValidationCounters()
    totals = FeeTotals()
    samples: list[dict[str, Any]] = []
    price_samples: list[float] = []

    prev: Tick | None = None
    product = ""
    instrument = ""

    for row in iter_tick_rows(path, max_rows=max_rows):
        t = tick_from_row(row)
        if not product:
            product = product_code_from_instrument_id(t.instrument_id)
            instrument = t.instrument_id
        spec = contract_spec_for_instrument(t.instrument_id)
        d: TickDelta = compute_delta(prev, t, spec=spec)
        prev = t
        counters.ticks += 1

        if d.reset:
            counters.resets += 1
            continue
        if d.d_volume <= 0:
            continue
        counters.trades += 1
        totals.volume += int(d.d_volume)

        if d.est_trade_price is None or float(d.est_trade_price) <= 0:
            counters.missing_est_price += 1
            if sample_limit and len(samples) < sample_limit:
                samples.append(
                    {
                        "time": f"{t.update_time}.{t.update_millisec:03d}",
                        "instrument": t.instrument_id,
                        "dV": int(d.d_volume),
                        "dTurn": float(d.d_turnover),
                        "reason": "missing_est_trade_price",
                    }
                )
            continue

        if price_sample_limit and len(price_samples) < price_sample_limit:
            price_samples.append(float(d.est_trade_price))

        entry = fee_config.get(product.upper())
        if entry is None:
            counters.missing_fee_config += 1
            if sample_limit and len(samples) < sample_limit:
                samples.append(
                    {
                        "time": f"{t.update_time}.{t.update_millisec:03d}",
                        "instrument": t.instrument_id,
                        "product": product,
                        "dV": int(d.d_volume),
                        "est_price": float(d.est_trade_price),
                        "reason": "missing_fee_config",
                    }
                )
            continue

        gross_per_lot = entry.model.fee.gross_fee_per_lot(price=float(d.est_trade_price), spec=spec)
        rebate_per_lot = entry.model.rebate.rebate_per_lot(
            price=float(d.est_trade_price), spec=spec, gross_fee_per_lot=gross_per_lot
        )
        net_per_lot = float(gross_per_lot) - float(rebate_per_lot)

        totals.gross_fee += float(gross_per_lot) * int(d.d_volume)
        totals.rebate += float(rebate_per_lot) * int(d.d_volume)
        totals.net_fee += float(net_per_lot) * int(d.d_volume)

        if entry.fee_per_lot is not None:
            if abs(float(net_per_lot) - float(entry.fee_per_lot)) > float(fee_per_lot_tol):
                counters.fee_per_lot_mismatch += 1
                if sample_limit and len(samples) < sample_limit:
                    samples.append(
                        {
                            "time": f"{t.update_time}.{t.update_millisec:03d}",
                            "instrument": t.instrument_id,
                            "product": product,
                            "dV": int(d.d_volume),
                            "est_price": float(d.est_trade_price),
                            "net_per_lot": float(net_per_lot),
                            "fee_per_lot": float(entry.fee_per_lot),
                            "reason": "fee_per_lot_mismatch",
                        }
                    )

        if entry.model.rebate.mode == "ratio_of_fee" and gross_per_lot > 0:
            implied = float(rebate_per_lot) / float(gross_per_lot)
            if abs(implied - float(entry.model.rebate.value)) > float(rebate_ratio_tol):
                counters.rebate_ratio_mismatch += 1
                if sample_limit and len(samples) < sample_limit:
                    samples.append(
                        {
                            "time": f"{t.update_time}.{t.update_millisec:03d}",
                            "instrument": t.instrument_id,
                            "product": product,
                            "dV": int(d.d_volume),
                            "est_price": float(d.est_trade_price),
                            "implied_rebate_ratio": float(implied),
                            "expected_rebate_ratio": float(entry.model.rebate.value),
                            "reason": "rebate_ratio_mismatch",
                        }
                    )

    return {
        "file": str(path),
        "product": product,
        "instrument": instrument,
        "counters": counters.to_dict(),
        "totals": totals.to_dict(),
        "price_samples": price_samples,
        "samples": samples,
    }


def _static_summary(
    *,
    product: str,
    entry: FeeConfigEntry,
    spec_mult: float,
    prices: list[float],
    samples: int,
    fee_per_lot_tol: float,
    seed: int = 0,
) -> dict[str, Any]:
    if not prices:
        return {"product": product, "skipped": True, "reason": "no_prices"}
    rng = random.Random(int(seed))
    n = min(int(samples), len(prices)) if len(prices) > 0 else 0
    chosen = [prices[rng.randrange(0, len(prices))] for _ in range(n)]
    gross = []
    rebate = []
    net = []
    mism = 0
    max_abs_err = 0.0
    spec = ContractSpec(product=product, multiplier=float(spec_mult), tick_size=None)
    for p in chosen:
        fee = entry.model.fee.gross_fee_per_lot(price=float(p), spec=spec)
        r = entry.model.rebate.rebate_per_lot(price=float(p), spec=spec, gross_fee_per_lot=fee)
        gross.append(fee)
        rebate.append(r)
        net_fee = fee - r
        net.append(net_fee)
        if entry.fee_per_lot is not None:
            ae = abs(net_fee - float(entry.fee_per_lot))
            max_abs_err = max(max_abs_err, ae)
            if ae > float(fee_per_lot_tol):
                mism += 1
    def _mean(xs: list[float]) -> float:
        return float(sum(xs) / len(xs)) if xs else 0.0

    rep: dict[str, Any] = {
        "product": product,
        "samples": int(n),
        "gross_per_lot": {"min": float(min(gross)), "mean": _mean(gross), "max": float(max(gross))} if gross else {},
        "rebate_per_lot": {"min": float(min(rebate)), "mean": _mean(rebate), "max": float(max(rebate))} if rebate else {},
        "net_fee_per_lot": {"min": float(min(net)), "mean": _mean(net), "max": float(max(net))} if net else {},
    }
    if entry.fee_per_lot is not None:
        rep["fee_per_lot"] = float(entry.fee_per_lot)
        rep["fee_per_lot_mismatch"] = int(mism)
        rep["fee_per_lot_max_abs_error"] = float(max_abs_err)
    return rep


def validate_fee_dir(
    directory: str | Path,
    *,
    fee_config_path: str | Path,
    instrument_filters: list[str] | None = None,
    max_files: int = 100,
    max_rows_per_file: int = 0,
    fee_per_lot_tol: float = 0.01,
    rebate_ratio_tol: float = 0.02,
    samples_per_file: int = 0,
    static_samples: int = 0,
    static_seed: int = 0,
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

    fee_cfg = load_fee_config_json(fee_config_path)
    filters = list(instrument_filters or [])

    files = [p for p in root.rglob("*.csv") if p.is_file()]
    files.sort()
    selected = []
    for p in files:
        if _matches_any(p.name, filters):
            selected.append(p)
        if len(selected) >= max_files:
            break

    by_product_counters: dict[str, FeeValidationCounters] = {}
    by_product_totals: dict[str, FeeTotals] = {}
    price_samples_by_product: dict[str, list[float]] = {}
    spec_multiplier_by_product: dict[str, float] = {}
    file_reports: list[dict[str, Any]] = []

    for p in selected:
        rep = validate_fee_file(
            p,
            fee_config=fee_cfg,
            max_rows=max_rows_per_file,
            fee_per_lot_tol=fee_per_lot_tol,
            rebate_ratio_tol=rebate_ratio_tol,
            sample_limit=samples_per_file,
            price_sample_limit=200 if static_samples else 0,
        )
        file_reports.append({k: rep.get(k) for k in ("file", "product", "instrument", "counters", "totals", "samples")})
        product = str(rep.get("product", "")).upper()
        if product:
            c = rep.get("counters", {}) or {}
            t = rep.get("totals", {}) or {}
            vc = FeeValidationCounters(
                ticks=int(c.get("ticks", 0)),
                resets=int(c.get("resets", 0)),
                trades=int(c.get("trades", 0)),
                missing_fee_config=int(c.get("missing_fee_config", 0)),
                missing_est_price=int(c.get("missing_est_price", 0)),
                fee_per_lot_mismatch=int(c.get("fee_per_lot_mismatch", 0)),
                rebate_ratio_mismatch=int(c.get("rebate_ratio_mismatch", 0)),
            )
            tt = FeeTotals(
                volume=int(t.get("volume", 0)),
                gross_fee=float(t.get("gross_fee", 0.0)),
                rebate=float(t.get("rebate", 0.0)),
                net_fee=float(t.get("net_fee", 0.0)),
            )
            agg_c = by_product_counters.get(product) or FeeValidationCounters()
            agg_c.ticks += vc.ticks
            agg_c.resets += vc.resets
            agg_c.trades += vc.trades
            agg_c.missing_fee_config += vc.missing_fee_config
            agg_c.missing_est_price += vc.missing_est_price
            agg_c.fee_per_lot_mismatch += vc.fee_per_lot_mismatch
            agg_c.rebate_ratio_mismatch += vc.rebate_ratio_mismatch
            by_product_counters[product] = agg_c

            agg_t = by_product_totals.get(product) or FeeTotals()
            agg_t.volume += tt.volume
            agg_t.gross_fee += tt.gross_fee
            agg_t.rebate += tt.rebate
            agg_t.net_fee += tt.net_fee
            by_product_totals[product] = agg_t

            if static_samples:
                ps = list(rep.get("price_samples") or [])
                if ps:
                    existing = price_samples_by_product.get(product) or []
                    remaining = max(0, 500 - len(existing))
                    if remaining > 0:
                        existing.extend(ps[:remaining])
                    price_samples_by_product[product] = existing
                if product not in spec_multiplier_by_product and rep.get("instrument"):
                    spec = contract_spec_for_instrument(str(rep.get("instrument")))
                    spec_multiplier_by_product[product] = float(spec.multiplier)

    static_report: list[dict[str, Any]] = []
    if static_samples:
        for product, entry in sorted(fee_cfg.items()):
            prices = price_samples_by_product.get(product, [])
            mult = spec_multiplier_by_product.get(product, 0.0)
            if mult <= 0:
                static_report.append({"product": product, "skipped": True, "reason": "no_multiplier_seen"})
                continue
            static_report.append(
                _static_summary(
                    product=product,
                    entry=entry,
                    spec_mult=mult,
                    prices=prices,
                    samples=int(static_samples),
                    fee_per_lot_tol=float(fee_per_lot_tol),
                    seed=int(static_seed),
                )
            )

    def _totals_with_ratios(product: str) -> dict[str, Any]:
        totals = by_product_totals.get(product) or FeeTotals()
        gross = float(totals.gross_fee)
        rebate = float(totals.rebate)
        implied_rebate_ratio = (rebate / gross) if gross > 0 else None
        avg_gross_per_lot = (gross / float(totals.volume)) if totals.volume > 0 else None
        avg_net_per_lot = (float(totals.net_fee) / float(totals.volume)) if totals.volume > 0 else None
        return {
            **totals.to_dict(),
            "implied_rebate_ratio": implied_rebate_ratio,
            "avg_gross_fee_per_lot": avg_gross_per_lot,
            "avg_net_fee_per_lot": avg_net_per_lot,
        }

    return {
        "directory": str(root),
        "filters": filters,
        "fee_config_path": str(fee_config_path),
        "files_scanned": len(file_reports),
        "by_product": {
            k: {
                "counters": by_product_counters.get(k, FeeValidationCounters()).to_dict(),
                "totals": _totals_with_ratios(k),
            }
            for k in sorted(set(by_product_counters) | set(by_product_totals))
        },
        "static": static_report,
        "files": file_reports[: min(len(file_reports), 50)],
    }
