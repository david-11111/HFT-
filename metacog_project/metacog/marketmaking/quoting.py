from __future__ import annotations

from dataclasses import dataclass

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec, contract_spec_for_instrument
from ..marketdata.tick_csv import Tick
from .touch_fill import Quote


@dataclass(frozen=True, slots=True)
class DynamicQuoterConfig:
    # If spread (in ticks) is large enough, allow improving inside by 1 tick on both sides.
    improve_min_spread_ticks: int = 3
    # EWMA volatility threshold (in price units). Above this, fall back to join_best.
    vol_ewma_threshold: float = 0.0
    # Optional: EWMA volatility threshold in ticks. If set, overrides vol_ewma_threshold.
    vol_ewma_threshold_ticks: float | None = None
    # EWMA smoothing for absolute mid changes.
    vol_ewma_alpha: float = 0.2
    # If order book imbalance is extreme, avoid improving (adverse selection risk proxy).
    imbalance_abs_threshold: float = 0.6
    # Inventory skew in ticks per lot: shift center away from inventory.
    inventory_skew_ticks_per_lot: float = 0.0
    # Hard inventory limit for quoting (soft in simulator): if exceeded, quote to reduce inventory only.
    max_inventory_lots: int | None = None

    def validate(self) -> None:
        if not isinstance(self.improve_min_spread_ticks, int) or self.improve_min_spread_ticks < 1:
            raise ValidationError("improve_min_spread_ticks must be int>=1")
        if not isinstance(self.vol_ewma_threshold, (float, int)) or float(self.vol_ewma_threshold) < 0:
            raise ValidationError("vol_ewma_threshold must be non-negative float")
        if self.vol_ewma_threshold_ticks is not None and (
            not isinstance(self.vol_ewma_threshold_ticks, (float, int)) or float(self.vol_ewma_threshold_ticks) < 0
        ):
            raise ValidationError("vol_ewma_threshold_ticks must be non-negative float|None")
        if not isinstance(self.vol_ewma_alpha, (float, int)) or not (0.0 < float(self.vol_ewma_alpha) <= 1.0):
            raise ValidationError("vol_ewma_alpha must be in (0,1]")
        if not isinstance(self.imbalance_abs_threshold, (float, int)) or not (0.0 <= float(self.imbalance_abs_threshold) <= 1.0):
            raise ValidationError("imbalance_abs_threshold must be in [0,1]")
        if not isinstance(self.inventory_skew_ticks_per_lot, (float, int)):
            raise ValidationError("inventory_skew_ticks_per_lot must be float")
        if self.max_inventory_lots is not None and (not isinstance(self.max_inventory_lots, int) or self.max_inventory_lots <= 0):
            raise ValidationError("max_inventory_lots must be positive int|None")


def _imbalance(bid_vol1: int, ask_vol1: int) -> float:
    b = float(max(0, int(bid_vol1)))
    a = float(max(0, int(ask_vol1)))
    denom = b + a
    if denom <= 0:
        return 0.0
    return (b - a) / denom


class DynamicQuoter:
    """Stateful quoter that switches Join Best / Improve-by-1-Tick.

    Decision uses current L1 spread, a simple EWMA volatility proxy, imbalance, and inventory skew.
    """

    def __init__(self, *, cfg: DynamicQuoterConfig | None = None, spec: ContractSpec | None = None) -> None:
        self._cfg = cfg or DynamicQuoterConfig()
        self._cfg.validate()
        self._spec = spec
        self._prev_mid: float | None = None
        self._vol_ewma: float = 0.0

    @property
    def vol_ewma(self) -> float:
        return float(self._vol_ewma)

    def __call__(self, tick: Tick, inv_lots: int) -> Quote:
        return self.quote(tick, inv_lots)

    def quote(self, tick: Tick, inv_lots: int, *, cfg: DynamicQuoterConfig | None = None, spec: ContractSpec | None = None) -> Quote:
        tick.validate()
        if not isinstance(inv_lots, int):
            raise ValidationError("inv_lots must be int")
        cfg2 = cfg or self._cfg
        cfg2.validate()
        spec2 = spec or self._spec or contract_spec_for_instrument(tick.instrument_id)
        spec2.validate()
        if spec2.tick_size is None:
            raise ValidationError("tick_size required for dynamic quoting")
        tick_size = float(spec2.tick_size)

        bid1 = float(tick.bid_price1)
        ask1 = float(tick.ask_price1)
        if bid1 <= 0 or ask1 <= 0 or bid1 >= ask1:
            raise ValidationError("invalid L1 prices")
        mid = 0.5 * (bid1 + ask1)

        if self._prev_mid is not None:
            dm = abs(mid - float(self._prev_mid))
            a = float(cfg2.vol_ewma_alpha)
            self._vol_ewma = (1.0 - a) * float(self._vol_ewma) + a * dm
        self._prev_mid = mid

        spread = ask1 - bid1
        spread_ticks = int(round(spread / tick_size)) if tick_size > 0 else 0
        imb = _imbalance(tick.bid_volume1, tick.ask_volume1)

        allow_improve = True
        if spread_ticks < int(cfg2.improve_min_spread_ticks):
            allow_improve = False

        vol_threshold_price = float(cfg2.vol_ewma_threshold)
        if cfg2.vol_ewma_threshold_ticks is not None:
            vol_threshold_price = float(cfg2.vol_ewma_threshold_ticks) * tick_size
        if vol_threshold_price > 0 and self._vol_ewma > vol_threshold_price:
            allow_improve = False

        if abs(imb) >= float(cfg2.imbalance_abs_threshold):
            allow_improve = False

        skew_ticks = float(cfg2.inventory_skew_ticks_per_lot) * float(inv_lots)
        skew = skew_ticks * tick_size

        # Base: join best.
        bid = bid1 - skew
        ask = ask1 - skew

        # Improve inside by 1 tick on both sides if allowed.
        # Note: improving both sides by 1 tick is only safe when spread is strictly > 2 ticks;
        # with exactly 2 ticks, the inside prices meet (bid==ask) which is invalid.
        if allow_improve and spread_ticks >= 3:
            bid = min(ask1 - tick_size, bid1 + tick_size) - skew
            ask = max(bid1 + tick_size, ask1 - tick_size) - skew

        # If inventory beyond cap, only quote to reduce inventory.
        cap = cfg2.max_inventory_lots
        if cap is not None and abs(inv_lots) >= cap:
            if inv_lots > 0:
                # long: don't bid
                bid = max(0.0, bid - 1000.0 * tick_size)
            elif inv_lots < 0:
                # short: don't ask
                ask = ask + 1000.0 * tick_size

        q = Quote(bid=float(bid), ask=float(ask))
        q.validate()
        return q
