from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import math

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec, contract_spec_for_instrument
from ..marketdata.tick_csv import Tick, compute_delta


Side = Literal["buy", "sell", "unknown"]


def mid_price(tick: Tick) -> float | None:
    tick.validate()
    b = float(tick.bid_price1)
    a = float(tick.ask_price1)
    if b > 0 and a > 0 and a >= b:
        return (a + b) / 2.0
    return None


def classify_aggressor_side(est_trade_price: float, tick: Tick, *, tol: float) -> Side:
    """Infer aggressor side from est_trade_price vs L1 quote.

    If aggressor is buy (hit ask), maker fill is sell; if aggressor is sell (hit bid), maker fill is buy.
    """
    tick.validate()
    p = float(est_trade_price)
    b = float(tick.bid_price1)
    a = float(tick.ask_price1)
    if b <= 0 or a <= 0 or a < b:
        return "unknown"
    if abs(p - a) <= float(tol):
        return "buy"
    if abs(p - b) <= float(tol):
        return "sell"
    m = (a + b) / 2.0
    if p > m + float(tol):
        return "buy"
    if p < m - float(tol):
        return "sell"
    return "unknown"


@dataclass(frozen=True, slots=True)
class BucketKey:
    spread_bucket: str
    imb_bucket: str
    vol_bucket: str

    def as_str(self) -> str:
        return f"spread={self.spread_bucket}|imb={self.imb_bucket}|vol={self.vol_bucket}"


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


def _bucket_imb(imb: float | None) -> str:
    if imb is None or not isinstance(imb, (float, int)) or math.isnan(float(imb)):
        return "na"
    v = float(imb)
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


def imbalance(tick: Tick) -> float | None:
    tick.validate()
    b = int(tick.bid_volume1)
    a = int(tick.ask_volume1)
    denom = b + a
    if denom <= 0:
        return None
    return (b - a) / float(denom)


def bucket_key_for_tick(
    tick: Tick,
    *,
    spec: ContractSpec | None = None,
    vol_ewma_ticks: float | None = None,
) -> BucketKey:
    tick.validate()
    spec2 = spec or contract_spec_for_instrument(tick.instrument_id)
    spec2.validate()
    spread_ticks = None
    if spec2.tick_size and float(tick.ask_price1) > 0 and float(tick.bid_price1) > 0:
        spread_ticks = int(round((float(tick.ask_price1) - float(tick.bid_price1)) / float(spec2.tick_size)))
    return BucketKey(
        spread_bucket=_bucket_spread(spread_ticks),
        imb_bucket=_bucket_imb(imbalance(tick)),
        vol_bucket=_bucket_vol(vol_ewma_ticks),
    )


@dataclass(slots=True)
class BucketStats:
    n: int = 0
    ewma_pnl_ticks: float = 0.0

    def update(self, pnl_ticks: float, *, alpha: float) -> None:
        if not isinstance(alpha, (float, int)) or not (0.0 < float(alpha) <= 1.0):
            raise ValidationError("alpha must be in (0,1]")
        x = float(pnl_ticks)
        if self.n == 0:
            self.ewma_pnl_ticks = x
        else:
            a = float(alpha)
            self.ewma_pnl_ticks = (1.0 - a) * float(self.ewma_pnl_ticks) + a * x
        self.n += 1


@dataclass(frozen=True, slots=True)
class PendingMakerFill:
    settle_time_s: float
    maker_side: Literal["buy", "sell"]
    fill_price: float
    lots: int
    bucket: str


class MarkToMidEdgeEstimator:
    """Online estimator of maker edge using mark-to-mid after tau seconds.

    Updates only from past data (fills settle in the future), so it is safe to use in backtests.
    """

    def __init__(self, *, tau_s: float = 1.0, alpha: float = 0.2, spec: ContractSpec | None = None) -> None:
        if not isinstance(tau_s, (float, int)) or float(tau_s) <= 0:
            raise ValidationError("tau_s must be positive float")
        if not isinstance(alpha, (float, int)) or not (0.0 < float(alpha) <= 1.0):
            raise ValidationError("alpha must be in (0,1]")
        self._tau_s = float(tau_s)
        self._alpha = float(alpha)
        self._spec = spec
        self._prev_mid: float | None = None
        self._vol_ewma_ticks: float | None = None
        self._pending: list[PendingMakerFill] = []
        self._stats: dict[str, BucketStats] = {}
        self._prev_tick: Tick | None = None

    @property
    def tau_s(self) -> float:
        return float(self._tau_s)

    @property
    def vol_ewma_ticks(self) -> float | None:
        return None if self._vol_ewma_ticks is None else float(self._vol_ewma_ticks)

    def score_ticks(self, bucket: str) -> float:
        s = self._stats.get(str(bucket))
        return float(s.ewma_pnl_ticks) if s and s.n > 0 else 0.0

    def observe_tick(self, tick: Tick, *, time_s: float) -> None:
        tick.validate()
        if not isinstance(time_s, (float, int)):
            raise ValidationError("time_s must be float")

        spec2 = self._spec or contract_spec_for_instrument(tick.instrument_id)
        spec2.validate()
        if spec2.tick_size is None:
            raise ValidationError("tick_size required")

        m = mid_price(tick)
        if m is not None and self._prev_mid is not None:
            dm_ticks = abs(float(m) - float(self._prev_mid)) / float(spec2.tick_size)
            self._vol_ewma_ticks = dm_ticks if self._vol_ewma_ticks is None else (self._alpha * dm_ticks + (1.0 - self._alpha) * float(self._vol_ewma_ticks))
        self._prev_mid = m

        # Settle due fills.
        if m is not None:
            i = 0
            while i < len(self._pending):
                pf = self._pending[i]
                if float(time_s) + 1e-9 < float(pf.settle_time_s):
                    break
                fill = float(pf.fill_price)
                mid_f = float(m)
                pnl_price = (mid_f - fill) if pf.maker_side == "buy" else (fill - mid_f)
                pnl_ticks = pnl_price / float(spec2.tick_size)
                st = self._stats.get(pf.bucket)
                if st is None:
                    st = BucketStats()
                    self._stats[pf.bucket] = st
                st.update(float(pnl_ticks), alpha=self._alpha)
                i += 1
            if i:
                self._pending = self._pending[i:]

        # Detect trades and enqueue fills.
        d = compute_delta(self._prev_tick, tick, spec=spec2)
        self._prev_tick = tick
        if d.reset or d.d_volume <= 0 or d.est_trade_price is None or float(d.est_trade_price) <= 0:
            return

        tol = float(spec2.tick_size) / 2.0
        aggr = classify_aggressor_side(float(d.est_trade_price), tick, tol=tol)
        if aggr == "unknown":
            return
        maker_side: Literal["buy", "sell"] = "sell" if aggr == "buy" else "buy"
        bucket = bucket_key_for_tick(tick, spec=spec2, vol_ewma_ticks=self._vol_ewma_ticks).as_str()
        self._pending.append(
            PendingMakerFill(
                settle_time_s=float(time_s) + float(self._tau_s),
                maker_side=maker_side,
                fill_price=float(d.est_trade_price),
                lots=int(d.d_volume),
                bucket=str(bucket),
            )
        )

