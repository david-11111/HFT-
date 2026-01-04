from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ..errors import ValidationError
from .contracts import ContractSpec, contract_spec_for_instrument


@dataclass(frozen=True, slots=True)
class Tick:
    trading_day: str
    instrument_id: str
    update_time: str
    update_millisec: int
    last_price: float
    volume: int  # cumulative lots
    bid_price1: float
    bid_volume1: int
    ask_price1: float
    ask_volume1: int
    average_price: float
    turnover: float  # cumulative turnover (currency)
    open_interest: float
    upper_limit_price: float
    lower_limit_price: float

    def validate(self) -> None:
        if not isinstance(self.trading_day, str) or not self.trading_day:
            raise ValidationError("trading_day must be non-empty str")
        if not isinstance(self.instrument_id, str) or not self.instrument_id:
            raise ValidationError("instrument_id must be non-empty str")
        if not isinstance(self.update_time, str) or not self.update_time:
            raise ValidationError("update_time must be non-empty str")
        if not isinstance(self.update_millisec, int) or self.update_millisec < 0 or self.update_millisec > 999:
            raise ValidationError("update_millisec out of range")
        if not isinstance(self.volume, int) or self.volume < 0:
            raise ValidationError("volume must be non-negative int")
        for name in ("last_price", "bid_price1", "ask_price1", "average_price", "turnover", "open_interest", "upper_limit_price", "lower_limit_price"):
            v = getattr(self, name)
            if not isinstance(v, (float, int)):
                raise ValidationError(f"{name} must be float")


@dataclass(frozen=True, slots=True)
class TickDelta:
    d_volume: int
    d_turnover: float
    reset: bool
    est_trade_price: float | None


def compute_delta(prev: Tick | None, cur: Tick, *, spec: ContractSpec | None = None) -> TickDelta:
    cur.validate()
    if prev is not None:
        prev.validate()
        if prev.trading_day != cur.trading_day or prev.instrument_id != cur.instrument_id:
            raise ValidationError("prev/cur must be from the same trading_day and instrument_id")

    spec2 = spec or contract_spec_for_instrument(cur.instrument_id)

    if prev is None:
        return TickDelta(d_volume=0, d_turnover=0.0, reset=True, est_trade_price=None)

    d_volume = cur.volume - prev.volume
    d_turnover = float(cur.turnover) - float(prev.turnover)
    reset = d_volume < 0 or d_turnover < 0
    if reset:
        return TickDelta(d_volume=0, d_turnover=0.0, reset=True, est_trade_price=None)

    est = None
    if d_volume > 0:
        est = d_turnover / (d_volume * float(spec2.multiplier))
    return TickDelta(d_volume=int(d_volume), d_turnover=float(d_turnover), reset=False, est_trade_price=est)


def iter_deltas(ticks: Iterable[Tick]) -> list[TickDelta]:
    prev: Tick | None = None
    out: list[TickDelta] = []
    for t in ticks:
        out.append(compute_delta(prev, t))
        prev = t
    return out


def validate_estimated_trade_price(
    tick: Tick,
    delta: TickDelta,
    *,
    max_rel_error_to_last: float = 0.01,
) -> list[str]:
    if not isinstance(max_rel_error_to_last, (float, int)) or float(max_rel_error_to_last) <= 0:
        raise ValidationError("max_rel_error_to_last must be positive float")
    tick.validate()
    failures: list[str] = []
    if delta.reset or delta.d_volume <= 0 or delta.est_trade_price is None:
        return failures
    est = float(delta.est_trade_price)
    last = float(tick.last_price)
    upper = float(tick.upper_limit_price)
    lower = float(tick.lower_limit_price)
    if upper and est > upper * 1.001:
        failures.append("est_trade_price_above_upper_limit")
    if lower and est < lower * 0.999:
        failures.append("est_trade_price_below_lower_limit")
    if last > 0:
        rel = abs(est - last) / last
        if rel > float(max_rel_error_to_last):
            failures.append("est_trade_price_far_from_last")
    return failures


def is_price_on_tick(price: float, *, tick_size: float, tol: float = 1e-9) -> bool:
    if not isinstance(price, (float, int)):
        raise ValidationError("price must be float")
    if not isinstance(tick_size, (float, int)) or float(tick_size) <= 0:
        raise ValidationError("tick_size must be positive float")
    if not isinstance(tol, (float, int)) or float(tol) < 0:
        raise ValidationError("tol must be non-negative float")
    p = float(price)
    t = float(tick_size)
    if p == 0:
        return True
    # Check if p/t is (near) integer.
    x = p / t
    n = round(x)
    return abs(x - n) <= float(tol)


def validate_tick_multiple(
    tick: Tick,
    delta: TickDelta,
    *,
    spec: ContractSpec | None = None,
    tol: float = 1e-9,
    enforce_when_multi_lot: bool = False,
) -> list[str]:
    """Validate estimated trade price is aligned to tick_size."""
    tick.validate()
    if delta.reset or delta.d_volume <= 0 or delta.est_trade_price is None:
        return []
    # When dV>1, est_trade_price is an average over multiple trades and can legitimately
    # fall between ticks even if each individual trade was tick-aligned.
    if int(delta.d_volume) != 1 and not enforce_when_multi_lot:
        return []
    spec2 = spec or contract_spec_for_instrument(tick.instrument_id)
    spec2.validate()
    if spec2.tick_size is None:
        return []
    ok = is_price_on_tick(float(delta.est_trade_price), tick_size=float(spec2.tick_size), tol=tol)
    return [] if ok else ["est_trade_price_not_on_tick"]


def tick_from_row(row: dict[str, Any]) -> Tick:
    if not isinstance(row, dict):
        raise ValidationError("row must be dict")
    try:
        return Tick(
            trading_day=str(row.get("TradingDay", "")),
            instrument_id=str(row.get("InstrumentID", "")),
            update_time=str(row.get("UpdateTime", "")),
            update_millisec=int(row.get("UpdateMillisec", 0) or 0),
            last_price=float(row.get("LastPrice", 0.0) or 0.0),
            volume=int(float(row.get("Volume", 0) or 0)),
            bid_price1=float(row.get("BidPrice1", 0.0) or 0.0),
            bid_volume1=int(float(row.get("BidVolume1", 0) or 0)),
            ask_price1=float(row.get("AskPrice1", 0.0) or 0.0),
            ask_volume1=int(float(row.get("AskVolume1", 0) or 0)),
            average_price=float(row.get("AveragePrice", 0.0) or 0.0),
            turnover=float(row.get("Turnover", 0.0) or 0.0),
            open_interest=float(row.get("OpenInterest", 0.0) or 0.0),
            upper_limit_price=float(row.get("UpperLimitPrice", 0.0) or 0.0),
            lower_limit_price=float(row.get("LowerLimitPrice", 0.0) or 0.0),
        )
    except Exception as e:
        raise ValidationError(f"invalid tick row: {type(e).__name__}") from e
