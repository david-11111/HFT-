from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec, contract_spec_for_instrument
from ..marketdata.tick_csv import Tick, TickDelta, compute_delta


@dataclass(frozen=True, slots=True)
class Quote:
    bid: float
    ask: float
    bid_lots: int = 1
    ask_lots: int = 1

    def validate(self) -> None:
        if not isinstance(self.bid, (float, int)) or not isinstance(self.ask, (float, int)):
            raise ValidationError("bid/ask must be float")
        if not isinstance(self.bid_lots, int) or not isinstance(self.ask_lots, int):
            raise ValidationError("bid_lots/ask_lots must be int")
        b = float(self.bid)
        a = float(self.ask)
        if b <= 0 or a <= 0:
            raise ValidationError("bid/ask must be > 0")
        if b >= a:
            raise ValidationError("bid must be < ask")
        if self.bid_lots < 0 or self.ask_lots < 0:
            raise ValidationError("bid_lots/ask_lots must be >= 0")


@dataclass(frozen=True, slots=True)
class Fill:
    side: str  # buy|sell
    price: float
    lots: int
    ts: str


@dataclass(frozen=True, slots=True)
class SimulationResult:
    fills: list[Fill]
    cash: float
    inventory_lots: int
    pnl: float


QuoteFn = Callable[[Tick, int], Quote]


def simulate_touch_fill(
    ticks: Iterable[Tick],
    *,
    quote_fn: QuoteFn,
    spec: ContractSpec | None = None,
    fee_per_lot: float = 0.0,
    max_inventory_lots: int | None = None,
) -> SimulationResult:
    if not callable(quote_fn):
        raise ValidationError("quote_fn must be callable")
    # fee_per_lot can be negative to model maker rebates.
    if not isinstance(fee_per_lot, (float, int)):
        raise ValidationError("fee_per_lot must be float")
    if max_inventory_lots is not None and (not isinstance(max_inventory_lots, int) or max_inventory_lots <= 0):
        raise ValidationError("max_inventory_lots must be positive int or None")

    fills: list[Fill] = []
    cash = 0.0
    inv = 0
    prev: Tick | None = None
    resolved_spec: ContractSpec | None = spec

    last_mid = None

    for cur in ticks:
        cur.validate()
        if resolved_spec is None:
            resolved_spec = contract_spec_for_instrument(cur.instrument_id)
        resolved_spec.validate()
        delta = compute_delta(prev, cur, spec=resolved_spec)
        prev = cur

        bid1 = float(cur.bid_price1)
        ask1 = float(cur.ask_price1)
        if bid1 > 0 and ask1 > 0 and bid1 < ask1:
            last_mid = 0.5 * (bid1 + ask1)

        if delta.reset or delta.d_volume <= 0:
            continue

        q = quote_fn(cur, inv)
        q.validate()

        # "触碰成交" (touch fill) rule using LastPrice trigger:
        # - If last_price <= our bid, treat as our bid got hit (buy fill)
        # - If last_price >= our ask, treat as our ask got lifted (sell fill)
        #
        # We cap fills by delta volume (lots) and inventory limits.
        last = float(cur.last_price)
        vol = int(delta.d_volume)
        if vol <= 0:
            continue

        def _cap_lots(desired: int, *, new_inv: int, direction: int) -> int:
            if desired <= 0:
                return 0
            if max_inventory_lots is None:
                return desired
            cap = int(max_inventory_lots)
            if cap <= 0:
                return 0
            # Reduce size so resulting inventory stays within cap.
            # direction: +1 for buy, -1 for sell
            cur_inv = int(inv)
            if direction not in (-1, 1):
                raise ValidationError("invalid direction")
            if abs(new_inv) <= cap:
                return desired
            if direction == 1:
                max_add = cap - cur_inv
                return max(0, min(desired, int(max_add)))
            # sell
            max_sub = cap + cur_inv
            return max(0, min(desired, int(max_sub)))

        # Determine fill direction. If both sides would trigger (crossed or stale quotes),
        # prefer the side that reduces inventory.
        buy_trigger = last > 0 and last <= float(q.bid)
        sell_trigger = last > 0 and last >= float(q.ask)
        if buy_trigger and sell_trigger:
            if inv > 0:
                buy_trigger = False
            elif inv < 0:
                sell_trigger = False
            else:
                # No inventory preference: ignore ambiguous tick.
                continue

        if buy_trigger:
            lots = _cap_lots(min(int(q.bid_lots), vol), new_inv=inv + min(int(q.bid_lots), vol), direction=1)
            if lots > 0:
                price = float(q.bid)
                cash -= price * lots * float(resolved_spec.multiplier)
                cash -= float(fee_per_lot) * lots
                inv += lots
                fills.append(Fill(side="buy", price=price, lots=lots, ts=f"{cur.update_time}.{cur.update_millisec:03d}"))
        elif sell_trigger:
            lots = _cap_lots(min(int(q.ask_lots), vol), new_inv=inv - min(int(q.ask_lots), vol), direction=-1)
            if lots > 0:
                price = float(q.ask)
                cash += price * lots * float(resolved_spec.multiplier)
                cash -= float(fee_per_lot) * lots
                inv -= lots
                fills.append(Fill(side="sell", price=price, lots=lots, ts=f"{cur.update_time}.{cur.update_millisec:03d}"))

    if resolved_spec is None:
        raise ValidationError("empty tick stream")
    if last_mid is None or last_mid <= 0:
        # Fall back to last traded price if book is missing.
        last_mid = float(prev.last_price) if prev is not None else 0.0
    pnl = cash + inv * float(last_mid) * float(resolved_spec.multiplier)
    return SimulationResult(fills=fills, cash=cash, inventory_lots=inv, pnl=pnl)
