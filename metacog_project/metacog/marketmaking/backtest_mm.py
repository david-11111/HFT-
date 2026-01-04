from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Iterable
import csv
import math

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec, contract_spec_for_instrument
from ..marketdata.tick_csv import Tick, compute_delta, tick_from_row
from .fees import FeeModel, FeeRule
from .edge_signal import MarkToMidEdgeEstimator, bucket_key_for_tick, mid_price
from .quoting import DynamicQuoter, DynamicQuoterConfig
from .sizing import PositionSizer, PositionSizerConfig
from .touch_fill import Fill, Quote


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


def iter_ticks_from_csv(path: Path, *, max_rows: int = 0) -> Iterable[Tick]:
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
            yield tick_from_row(row)
            n += 1
            if max_rows and n >= max_rows:
                return


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    tau_s: float = 1.0
    edge_alpha: float = 0.2
    max_inventory_lots: int | None = None  # hard safety cap

    quoter: DynamicQuoterConfig = DynamicQuoterConfig()
    sizer: PositionSizerConfig = PositionSizerConfig(base_lots=10, max_side_lots=30, max_total_lots=100)
    adaptive: "AdaptiveSwitchConfig | None" = None

    def validate(self) -> None:
        if not isinstance(self.tau_s, (float, int)) or float(self.tau_s) <= 0:
            raise ValidationError("tau_s must be positive float")
        if not isinstance(self.edge_alpha, (float, int)) or not (0.0 < float(self.edge_alpha) <= 1.0):
            raise ValidationError("edge_alpha must be in (0,1]")
        if self.max_inventory_lots is not None and (not isinstance(self.max_inventory_lots, int) or self.max_inventory_lots <= 0):
            raise ValidationError("max_inventory_lots must be positive int|None")
        self.quoter.validate()
        self.sizer.validate()
        if self.adaptive is not None:
            self.adaptive.validate()


@dataclass(frozen=True, slots=True)
class AdaptiveSwitchConfig:
    """Stepwise reward/penalty controller that switches between preset levels.

    - Every `window_fills` fills, compare current window PnL to the previous window.
    - Reward uses excess profit (delta of window PnL); penalty uses absolute loss of current window PnL.
    - Threshold `n` is derived from the previous window magnitude (scaled by `n_frac`).
    - Additional reward/penalty triggers occur every `step_ratio * n`.
    """

    window_fills: int = 20
    n_frac: float = 0.5
    step_ratio: float = 0.6
    max_level_step: int = 2

    def validate(self) -> None:
        if not isinstance(self.window_fills, int) or self.window_fills <= 0:
            raise ValidationError("adaptive.window_fills must be int>0")
        if not isinstance(self.n_frac, (float, int)) or not (0.0 < float(self.n_frac) <= 10.0):
            raise ValidationError("adaptive.n_frac must be in (0,10]")
        if not isinstance(self.step_ratio, (float, int)) or not (0.0 < float(self.step_ratio) <= 2.0):
            raise ValidationError("adaptive.step_ratio must be in (0,2]")
        if not isinstance(self.max_level_step, int) or self.max_level_step <= 0:
            raise ValidationError("adaptive.max_level_step must be int>0")


@dataclass(frozen=True, slots=True)
class AdaptiveLevel:
    name: str
    quoter: DynamicQuoterConfig
    sizer: PositionSizerConfig


def _make_adaptive_levels(*, base_quoter: DynamicQuoterConfig, base_sizer: PositionSizerConfig, hard_inv_cap: int | None) -> list[AdaptiveLevel]:
    base_quoter.validate()
    base_sizer.validate()

    q_cap = hard_inv_cap if hard_inv_cap is not None and hard_inv_cap > 0 else base_quoter.max_inventory_lots
    q0 = replace(base_quoter, max_inventory_lots=q_cap)

    def _scale_base_lots(mult: float) -> int:
        return max(0, int(round(float(base_sizer.base_lots) * float(mult))))

    levels: list[AdaptiveLevel] = [
        AdaptiveLevel(
            name="defensive",
            quoter=replace(
                q0,
                improve_min_spread_ticks=max(2, int(q0.improve_min_spread_ticks) + 1),
                vol_ewma_threshold_ticks=0.5 if q0.vol_ewma_threshold_ticks is None else min(0.5, float(q0.vol_ewma_threshold_ticks)),
                imbalance_abs_threshold=min(1.0, max(0.2, float(q0.imbalance_abs_threshold) * 0.8)),
                inventory_skew_ticks_per_lot=float(q0.inventory_skew_ticks_per_lot) + 0.02,
            ),
            sizer=replace(
                base_sizer,
                base_lots=_scale_base_lots(0.7),
                edge_ref_ticks=max(1e-6, float(base_sizer.edge_ref_ticks) * 1.6),
                k_pos=float(base_sizer.k_pos) * 1.8,
                k_vol=float(base_sizer.k_vol) * 1.6,
            ),
        ),
        AdaptiveLevel(
            name="neutral",
            quoter=q0,
            sizer=base_sizer,
        ),
        AdaptiveLevel(
            name="aggressive",
            quoter=replace(
                q0,
                improve_min_spread_ticks=max(2, int(q0.improve_min_spread_ticks) - 1),
                vol_ewma_threshold_ticks=2.0 if q0.vol_ewma_threshold_ticks is None else max(2.0, float(q0.vol_ewma_threshold_ticks)),
                imbalance_abs_threshold=min(0.9, max(0.2, float(q0.imbalance_abs_threshold) * 1.2)),
                inventory_skew_ticks_per_lot=max(0.0, float(q0.inventory_skew_ticks_per_lot) - 0.01),
            ),
            sizer=replace(
                base_sizer,
                base_lots=_scale_base_lots(1.4),
                edge_ref_ticks=max(1e-6, float(base_sizer.edge_ref_ticks) * 0.7),
                k_pos=max(0.0, float(base_sizer.k_pos) * 0.7),
                k_vol=max(0.0, float(base_sizer.k_vol) * 0.7),
            ),
        ),
        AdaptiveLevel(
            name="ultra",
            quoter=replace(
                q0,
                improve_min_spread_ticks=2,
                vol_ewma_threshold_ticks=3.0 if q0.vol_ewma_threshold_ticks is None else max(3.0, float(q0.vol_ewma_threshold_ticks)),
                imbalance_abs_threshold=min(0.95, max(0.2, float(q0.imbalance_abs_threshold) * 1.35)),
                inventory_skew_ticks_per_lot=max(0.0, float(q0.inventory_skew_ticks_per_lot) - 0.02),
            ),
            sizer=replace(
                base_sizer,
                base_lots=_scale_base_lots(1.8),
                edge_ref_ticks=max(1e-6, float(base_sizer.edge_ref_ticks) * 0.5),
                k_pos=max(0.0, float(base_sizer.k_pos) * 0.5),
                k_vol=max(0.0, float(base_sizer.k_vol) * 0.55),
            ),
        ),
    ]
    for lv in levels:
        if not isinstance(lv.name, str) or not lv.name:
            raise ValidationError("adaptive level name must be non-empty str")
        lv.quoter.validate()
        lv.sizer.validate()
    return levels


def _mtm_pnl(*, cash: float, inv_lots: int, mid: float, multiplier: float) -> float:
    if mid <= 0:
        return float(cash)
    return float(cash) + int(inv_lots) * float(mid) * float(multiplier)


EdgeScoreFn = Callable[[str], float]


def make_edge_score_fn(est: MarkToMidEdgeEstimator) -> EdgeScoreFn:
    if not isinstance(est, MarkToMidEdgeEstimator):
        raise ValidationError("est must be MarkToMidEdgeEstimator")

    def _score(bucket: str) -> float:
        return est.score_ticks(bucket)

    return _score


def make_quote_fn(
    *,
    spec: ContractSpec,
    cfg: BacktestConfig,
    edge_score: EdgeScoreFn,
    quoter: DynamicQuoter | None = None,
    sizer: PositionSizer | None = None,
) -> Callable[[Tick, int], Quote]:
    cfg.validate()
    spec.validate()
    if not callable(edge_score):
        raise ValidationError("edge_score must be callable")
    q = quoter or DynamicQuoter(cfg=cfg.quoter, spec=spec)
    s = sizer or PositionSizer(cfg.sizer)

    def _quote(tick: Tick, inv_lots: int, *, vol_ewma_ticks: float | None = None) -> Quote:
        prices = q.quote(tick, inv_lots, cfg=cfg.quoter, spec=spec)
        bucket = bucket_key_for_tick(tick, spec=spec, vol_ewma_ticks=vol_ewma_ticks).as_str()
        edge_ticks = float(edge_score(bucket))
        sized = s.size(edge_ticks=edge_ticks, net_pos_lots=int(inv_lots), vol_ewma_ticks=vol_ewma_ticks)
        out = Quote(bid=float(prices.bid), ask=float(prices.ask), bid_lots=int(sized.bid_lots), ask_lots=int(sized.ask_lots))
        out.validate()
        return out

    # Wrap to match QuoteFn signature while still allowing vol_ewma injection by closure.
    def _wrapped(tick: Tick, inv_lots: int) -> Quote:
        return _quote(tick, inv_lots, vol_ewma_ticks=None)

    return _wrapped


@dataclass(frozen=True, slots=True)
class BacktestResult:
    fills: list[Fill]
    cash: float
    inventory_lots: int
    pnl: float
    stats: dict[str, float | int]


def simulate_touch_fill_with_edge(
    ticks: Iterable[Tick],
    *,
    cfg: BacktestConfig,
    spec: ContractSpec | None = None,
    fee_per_lot: float = 0.0,
    fee_rate: float | None = None,
    eod_close_fee_rate: float | None = None,
    fee_aware: bool = False,
    fee_buffer_mult: float = 1.0,
) -> BacktestResult:
    cfg.validate()
    if not isinstance(fee_per_lot, (float, int)):
        raise ValidationError("fee_per_lot must be float")
    if fee_rate is not None and (not isinstance(fee_rate, (float, int)) or float(fee_rate) < 0):
        raise ValidationError("fee_rate must be non-negative float|None")
    if eod_close_fee_rate is not None and (
        not isinstance(eod_close_fee_rate, (float, int)) or float(eod_close_fee_rate) < 0
    ):
        raise ValidationError("eod_close_fee_rate must be non-negative float|None")
    if not isinstance(fee_aware, bool):
        raise ValidationError("fee_aware must be bool")
    if not isinstance(fee_buffer_mult, (float, int)) or float(fee_buffer_mult) <= 0 or float(fee_buffer_mult) > 100:
        raise ValidationError("fee_buffer_mult must be float in (0,100]")

    fills: list[Fill] = []
    cash = 0.0
    inv = 0
    turnover_notional = 0.0
    fees_paid = 0.0
    prev: Tick | None = None
    resolved_spec: ContractSpec | None = spec
    last_mid: float | None = None

    est: MarkToMidEdgeEstimator | None = None
    quoter: DynamicQuoter | None = None
    sizer: PositionSizer | None = None
    fee_model: FeeModel | None = None
    if fee_rate is not None and float(fee_rate) > 0:
        fee_model = FeeModel(fee=FeeRule(mode="percent_notional", value=float(fee_rate)))
    eod_close_fee_model: FeeModel | None = None
    if eod_close_fee_rate is not None and float(eod_close_fee_rate) > 0:
        eod_close_fee_model = FeeModel(fee=FeeRule(mode="percent_notional", value=float(eod_close_fee_rate)))
    edge_score: EdgeScoreFn | None = None

    def _ensure_components(cur: Tick) -> None:
        nonlocal resolved_spec, est, quoter, sizer, edge_score
        if resolved_spec is None:
            resolved_spec = contract_spec_for_instrument(cur.instrument_id)
        resolved_spec.validate()
        if est is None:
            est = MarkToMidEdgeEstimator(tau_s=float(cfg.tau_s), alpha=float(cfg.edge_alpha), spec=resolved_spec)
            edge_score = make_edge_score_fn(est)
        if quoter is None:
            quoter = DynamicQuoter(cfg=cfg.quoter, spec=resolved_spec)
        if sizer is None:
            sizer = PositionSizer(cfg.sizer)

    quotes_emitted = 0
    quotes_suppressed = 0
    trades_seen = 0
    volume_seen = 0

    adaptive_levels: list[AdaptiveLevel] | None = None
    adaptive_level_idx = 1
    adaptive_switches = 0
    adaptive_evals = 0
    adaptive_last_signal = 0
    pnl_snapshots: list[float] = []
    adaptive_fill_count = 0

    for cur in ticks:
        cur.validate()
        _ensure_components(cur)
        assert resolved_spec is not None and est is not None and quoter is not None and sizer is not None and edge_score is not None

        ts = _parse_time_s(cur.update_time, cur.update_millisec)
        est.observe_tick(cur, time_s=float(ts))

        d = compute_delta(prev, cur, spec=resolved_spec)
        prev = cur

        m = mid_price(cur)
        if m is not None:
            last_mid = float(m)

        if cfg.adaptive is not None and adaptive_levels is None:
            adaptive_levels = _make_adaptive_levels(
                base_quoter=cfg.quoter, base_sizer=cfg.sizer, hard_inv_cap=cfg.max_inventory_lots
            )
            adaptive_level_idx = min(max(0, adaptive_level_idx), len(adaptive_levels) - 1)
            sizer = PositionSizer(adaptive_levels[adaptive_level_idx].sizer)
            # Seed PnL snapshots with "0 fills" state to make 20-fill window deltas well-defined.
            pnl_snapshots = [0.0]
            adaptive_fill_count = 0

        if d.reset or d.d_volume <= 0:
            continue
        trades_seen += 1
        volume_seen += int(d.d_volume)

        # Build quote with current edge score; estimator's vol_ewma is derived from mid moves.
        bucket = bucket_key_for_tick(cur, spec=resolved_spec, vol_ewma_ticks=est.vol_ewma_ticks).as_str()
        edge_ticks = edge_score(bucket)
        fee_ticks = 0.0
        if fee_model is not None and fee_aware and last_mid is not None and last_mid > 0:
            tick_size = float(resolved_spec.tick_size) if resolved_spec.tick_size is not None else 1.0
            tick_value = max(1e-9, tick_size * float(resolved_spec.multiplier))
            fee_ccy = float(fee_model.net_fee_per_lot(price=float(last_mid), spec=resolved_spec))
            fee_ticks = (fee_ccy / float(tick_value)) * float(fee_buffer_mult)
        effective_edge_ticks = float(edge_ticks) - float(fee_ticks)
        active_quoter_cfg = cfg.quoter
        if adaptive_levels is not None:
            active_quoter_cfg = adaptive_levels[adaptive_level_idx].quoter
        prices = quoter.quote(cur, inv, cfg=active_quoter_cfg, spec=resolved_spec)
        sized = sizer.size(
            edge_ticks=float(effective_edge_ticks),
            net_pos_lots=int(inv),
            vol_ewma_ticks=est.vol_ewma_ticks,
        )
        q = Quote(bid=float(prices.bid), ask=float(prices.ask), bid_lots=int(sized.bid_lots), ask_lots=int(sized.ask_lots))
        q.validate()

        # Skip quoting if both sides are zero-sized.
        if int(q.bid_lots) <= 0 and int(q.ask_lots) <= 0:
            quotes_suppressed += 1
            continue
        quotes_emitted += 1

        last = float(cur.last_price)
        vol = int(d.d_volume)
        if vol <= 0:
            continue

        # "触碰成交" rule using LastPrice trigger; size is limited by both quote size and dV.
        buy_trigger = last > 0 and last <= float(q.bid) and int(q.bid_lots) > 0
        sell_trigger = last > 0 and last >= float(q.ask) and int(q.ask_lots) > 0
        if buy_trigger and sell_trigger:
            if inv > 0:
                buy_trigger = False
            elif inv < 0:
                sell_trigger = False
            else:
                continue

        hard_cap = cfg.max_inventory_lots

        def _cap(desired: int, *, direction: int) -> int:
            desired2 = max(0, int(desired))
            if desired2 == 0:
                return 0
            if hard_cap is None:
                return desired2
            cap = int(hard_cap)
            if direction == 1:
                return max(0, min(desired2, cap - int(inv)))
            return max(0, min(desired2, cap + int(inv)))

        if buy_trigger:
            desired = min(int(q.bid_lots), vol)
            lots = _cap(desired, direction=1)
            if lots > 0:
                price = float(q.bid)
                cash -= price * lots * float(resolved_spec.multiplier)
                turnover_notional += float(price) * float(resolved_spec.multiplier) * int(lots)
                if fee_model is not None:
                    fee = float(fee_model.net_fee_per_lot(price=price, spec=resolved_spec)) * int(lots)
                    cash -= fee
                    fees_paid += float(fee)
                else:
                    fee = float(fee_per_lot) * int(lots)
                    cash -= fee
                    fees_paid += float(fee)
                inv += lots
                fills.append(Fill(side="buy", price=price, lots=lots, ts=f"{cur.update_time}.{cur.update_millisec:03d}"))
        elif sell_trigger:
            desired = min(int(q.ask_lots), vol)
            lots = _cap(desired, direction=-1)
            if lots > 0:
                price = float(q.ask)
                cash += price * lots * float(resolved_spec.multiplier)
                turnover_notional += float(price) * float(resolved_spec.multiplier) * int(lots)
                if fee_model is not None:
                    fee = float(fee_model.net_fee_per_lot(price=price, spec=resolved_spec)) * int(lots)
                    cash -= fee
                    fees_paid += float(fee)
                else:
                    fee = float(fee_per_lot) * int(lots)
                    cash -= fee
                    fees_paid += float(fee)
                inv -= lots
                fills.append(Fill(side="sell", price=price, lots=lots, ts=f"{cur.update_time}.{cur.update_millisec:03d}"))

        if cfg.adaptive is not None and adaptive_levels is not None and len(fills) > 0 and last_mid is not None and last_mid > 0:
            # Record MTM PnL snapshot at each fill.
            adaptive_fill_count += 1
            pnl_snapshots.append(
                _mtm_pnl(
                    cash=float(cash),
                    inv_lots=int(inv),
                    mid=float(last_mid),
                    multiplier=float(resolved_spec.multiplier),
                )
            )
            wf = int(cfg.adaptive.window_fills)
            if wf > 0 and (adaptive_fill_count % wf) == 0:
                adaptive_evals += 1
                end = int(adaptive_fill_count)
                w0_start = end - wf
                w1_start = end - 2 * wf
                if w1_start >= 0 and w0_start >= 0:
                    w0 = float(pnl_snapshots[end] - pnl_snapshots[w0_start])
                    w1 = float(pnl_snapshots[w0_start] - pnl_snapshots[w1_start])

                    # n derived from previous window magnitude; x is 60% of n by default.
                    tick_size = float(resolved_spec.tick_size) if resolved_spec.tick_size is not None else 1.0
                    n_floor = max(1e-9, tick_size * float(resolved_spec.multiplier))
                    n = max(float(n_floor), abs(float(w1)) * float(cfg.adaptive.n_frac))
                    x = float(cfg.adaptive.step_ratio) * float(n)
                    if x > 0:
                        excess = float(w0 - w1)
                        k_pos = 0
                        if excess > n:
                            k_pos = int(math.floor((excess - n) / x)) + 1
                        k_neg = 0
                        if w0 < -n:
                            k_neg = int(math.floor(((-w0) - n) / x)) + 1
                        signal = int(k_pos) - int(k_neg)
                        adaptive_last_signal = int(signal)

                        if signal != 0:
                            step = min(int(cfg.adaptive.max_level_step), abs(int(signal)))
                            before = int(adaptive_level_idx)
                            if signal > 0:
                                adaptive_level_idx = min(len(adaptive_levels) - 1, int(adaptive_level_idx) + int(step))
                            else:
                                adaptive_level_idx = max(0, int(adaptive_level_idx) - int(step))
                            if int(adaptive_level_idx) != before:
                                adaptive_switches += 1
                                sizer = PositionSizer(adaptive_levels[int(adaptive_level_idx)].sizer)

    if resolved_spec is None:
        raise ValidationError("empty tick stream")
    if last_mid is None or last_mid <= 0:
        last_mid = float(prev.last_price) if prev is not None else 0.0

    eod_close_fee = 0.0
    if eod_close_fee_model is not None and last_mid is not None and last_mid > 0 and int(inv) != 0:
        eod_close_fee = float(eod_close_fee_model.net_fee_per_lot(price=float(last_mid), spec=resolved_spec)) * abs(
            int(inv)
        )
        cash -= float(eod_close_fee)
        fees_paid += float(eod_close_fee)

    pnl = cash + inv * float(last_mid) * float(resolved_spec.multiplier)
    stats: dict[str, float | int] = {
        "trades_seen": int(trades_seen),
        "volume_seen": int(volume_seen),
        "fills": int(len(fills)),
        "fill_volume": int(sum(f.lots for f in fills)),
        "turnover_notional": float(turnover_notional),
        "fees_paid": float(fees_paid),
        "eod_close_fee": float(eod_close_fee),
        "quotes_emitted": int(quotes_emitted),
        "quotes_suppressed": int(quotes_suppressed),
    }
    if cfg.adaptive is not None and adaptive_levels is not None:
        stats["adaptive_enabled"] = 1
        stats["adaptive_levels"] = int(len(adaptive_levels))
        stats["adaptive_level_idx"] = int(adaptive_level_idx)
        stats["adaptive_level_name"] = adaptive_levels[int(adaptive_level_idx)].name
        stats["adaptive_switches"] = int(adaptive_switches)
        stats["adaptive_evals"] = int(adaptive_evals)
        stats["adaptive_last_signal"] = int(adaptive_last_signal)
    return BacktestResult(fills=fills, cash=float(cash), inventory_lots=int(inv), pnl=float(pnl), stats=stats)
