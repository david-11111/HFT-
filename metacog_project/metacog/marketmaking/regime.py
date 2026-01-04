from __future__ import annotations

from dataclasses import dataclass
import re

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec, contract_spec_for_instrument
from ..marketdata.tick_csv import Tick
from .quoting import DynamicQuoter, DynamicQuoterConfig
from .touch_fill import Quote


_TIME = re.compile(r"^(\d{2}):(\d{2}):(\d{2})$")


def _time_to_seconds(hms: str) -> int:
    if not isinstance(hms, str) or not hms:
        raise ValidationError("time must be non-empty str")
    m = _TIME.match(hms.strip())
    if not m:
        raise ValidationError("time must be HH:MM:SS")
    hh = int(m.group(1))
    mm = int(m.group(2))
    ss = int(m.group(3))
    if hh < 0 or hh > 23 or mm < 0 or mm > 59 or ss < 0 or ss > 59:
        raise ValidationError("time out of range")
    return hh * 3600 + mm * 60 + ss


@dataclass(frozen=True, slots=True)
class Regime:
    name: str
    start_time: str  # HH:MM:SS
    end_time: str  # HH:MM:SS
    cfg: DynamicQuoterConfig

    def validate(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValidationError("regime.name must be non-empty str")
        s = _time_to_seconds(self.start_time)
        e = _time_to_seconds(self.end_time)
        if s == e:
            raise ValidationError("regime time window cannot be empty")
        self.cfg.validate()

    def matches(self, t: str) -> bool:
        ts = _time_to_seconds(t)
        s = _time_to_seconds(self.start_time)
        e = _time_to_seconds(self.end_time)
        # Support overnight windows: e.g. 21:00-02:30.
        if s < e:
            return s <= ts < e
        return ts >= s or ts < e


@dataclass(frozen=True, slots=True)
class RegimeSchedule:
    regimes: list[Regime]
    default_cfg: DynamicQuoterConfig = DynamicQuoterConfig()
    # Link table: improve_min_spread_ticks -> vol_threshold_ticks (EWMA(|Δmid|) in ticks).
    vol_link_table: dict[int, float] | None = None

    def validate(self) -> None:
        if not isinstance(self.regimes, list) or not all(isinstance(r, Regime) for r in self.regimes):
            raise ValidationError("regimes must be list[Regime]")
        for r in self.regimes:
            r.validate()
        self.default_cfg.validate()
        if self.vol_link_table is not None:
            if not isinstance(self.vol_link_table, dict) or not all(
                isinstance(k, int) and isinstance(v, (float, int)) for k, v in self.vol_link_table.items()
            ):
                raise ValidationError("vol_link_table must be dict[int,float]|None")

    def pick_cfg(self, update_time: str) -> DynamicQuoterConfig:
        for r in self.regimes:
            if r.matches(update_time):
                return r.cfg
        return self.default_cfg

    def apply_links(self, cfg: DynamicQuoterConfig) -> DynamicQuoterConfig:
        if self.vol_link_table is None:
            return cfg
        # If user didn't specify a vol threshold, infer it from link table (in ticks).
        if cfg.vol_ewma_threshold_ticks is not None or float(cfg.vol_ewma_threshold) > 0:
            return cfg
        linked = self.vol_link_table.get(int(cfg.improve_min_spread_ticks))
        if linked is None:
            return cfg
        return DynamicQuoterConfig(
            improve_min_spread_ticks=cfg.improve_min_spread_ticks,
            vol_ewma_threshold=cfg.vol_ewma_threshold,
            vol_ewma_alpha=cfg.vol_ewma_alpha,
            imbalance_abs_threshold=cfg.imbalance_abs_threshold,
            inventory_skew_ticks_per_lot=cfg.inventory_skew_ticks_per_lot,
            max_inventory_lots=cfg.max_inventory_lots,
            vol_ewma_threshold_ticks=float(linked),
        )


class RegimeQuoter:
    """Dynamic quoter with time-of-day schedule and linked parameters."""

    def __init__(
        self,
        *,
        schedule: RegimeSchedule,
        spec: ContractSpec | None = None,
    ) -> None:
        schedule.validate()
        self._schedule = schedule
        self._spec = spec
        self._core = DynamicQuoter(cfg=schedule.default_cfg, spec=spec)

    def __call__(self, tick: Tick, inv_lots: int) -> Quote:
        tick.validate()
        spec = self._spec or contract_spec_for_instrument(tick.instrument_id)
        cfg = self._schedule.pick_cfg(tick.update_time)
        cfg = self._schedule.apply_links(cfg)
        cfg.validate()
        return self._core.quote(tick, inv_lots, cfg=cfg, spec=spec)

