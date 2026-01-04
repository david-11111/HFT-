from __future__ import annotations

from dataclasses import dataclass
import math

from ..errors import ValidationError


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(float(lo), min(float(hi), float(x)))


@dataclass(frozen=True, slots=True)
class PositionSizerConfig:
    # Base lots per side when edge is "good" and risk is low.
    base_lots: int = 5
    # Per-side cap (your "单边不超30手").
    max_side_lots: int = 30
    # Total cap across both sides (your "双边100手").
    max_total_lots: int = 100

    # Edge normalization: edge_mult ~= edge_ticks / edge_ref_ticks (clipped).
    edge_ref_ticks: float = 0.2
    max_edge_mult: float = 3.0

    # Risk damping: exp(-k_pos*|pos|) * exp(-k_vol*vol_ewma_ticks)
    k_pos: float = 0.02
    k_vol: float = 0.15

    # Ensure some liquidity even when edge is weak (set 0 to allow fully off).
    min_lots: int = 0

    def validate(self) -> None:
        if not isinstance(self.base_lots, int) or self.base_lots < 0:
            raise ValidationError("base_lots must be int>=0")
        if not isinstance(self.max_side_lots, int) or self.max_side_lots <= 0:
            raise ValidationError("max_side_lots must be int>0")
        if not isinstance(self.max_total_lots, int) or self.max_total_lots <= 0:
            raise ValidationError("max_total_lots must be int>0")
        if self.max_total_lots < self.max_side_lots:
            raise ValidationError("max_total_lots must be >= max_side_lots")
        if not isinstance(self.edge_ref_ticks, (float, int)) or float(self.edge_ref_ticks) <= 0:
            raise ValidationError("edge_ref_ticks must be positive float")
        if not isinstance(self.max_edge_mult, (float, int)) or float(self.max_edge_mult) <= 0:
            raise ValidationError("max_edge_mult must be positive float")
        if not isinstance(self.k_pos, (float, int)) or float(self.k_pos) < 0:
            raise ValidationError("k_pos must be float>=0")
        if not isinstance(self.k_vol, (float, int)) or float(self.k_vol) < 0:
            raise ValidationError("k_vol must be float>=0")
        if not isinstance(self.min_lots, int) or self.min_lots < 0:
            raise ValidationError("min_lots must be int>=0")


@dataclass(frozen=True, slots=True)
class SizedLots:
    bid_lots: int
    ask_lots: int


class PositionSizer:
    """Size maker quotes using mark-to-mid edge (ticks) and risk damping.

    - If edge_ticks <= 0: size shrinks towards min_lots.
    - If edge_ticks > 0: size increases up to caps.
    - Inventory bias: when net position is long, reduce bid size; when short, reduce ask size.
    """

    def __init__(self, cfg: PositionSizerConfig | None = None) -> None:
        self._cfg = cfg or PositionSizerConfig()
        self._cfg.validate()

    def size(
        self,
        *,
        edge_ticks: float,
        net_pos_lots: int,
        vol_ewma_ticks: float | None = None,
    ) -> SizedLots:
        if not isinstance(edge_ticks, (float, int)):
            raise ValidationError("edge_ticks must be float")
        if not isinstance(net_pos_lots, int):
            raise ValidationError("net_pos_lots must be int")
        if vol_ewma_ticks is not None and not isinstance(vol_ewma_ticks, (float, int)):
            raise ValidationError("vol_ewma_ticks must be float|None")
        cfg = self._cfg

        # Edge multiplier: only reward positive edge; negative edge reduces to 0.
        edge_pos = max(0.0, float(edge_ticks))
        edge_mult = _clamp(edge_pos / float(cfg.edge_ref_ticks), 0.0, float(cfg.max_edge_mult))

        # Risk multiplier: shrink sizes as inventory or volatility grows.
        risk_mult = math.exp(-float(cfg.k_pos) * abs(int(net_pos_lots)))
        if vol_ewma_ticks is not None:
            risk_mult *= math.exp(-float(cfg.k_vol) * max(0.0, float(vol_ewma_ticks)))

        raw = float(cfg.base_lots) * edge_mult * float(risk_mult)
        target = int(round(raw))
        target = max(int(cfg.min_lots), min(int(cfg.max_side_lots), target))

        bid = target
        ask = target

        # Inventory bias: reduce the side that increases risk.
        # net_pos>0: long, reduce bids; net_pos<0: short, reduce asks.
        if net_pos_lots > 0:
            bid = max(int(cfg.min_lots), int(round(float(bid) * math.exp(-float(cfg.k_pos) * float(net_pos_lots)))))
        elif net_pos_lots < 0:
            ask = max(int(cfg.min_lots), int(round(float(ask) * math.exp(-float(cfg.k_pos) * float(-net_pos_lots)))))

        # Enforce total cap by scaling both sides down proportionally.
        total = bid + ask
        if total > int(cfg.max_total_lots) and total > 0:
            scale = float(cfg.max_total_lots) / float(total)
            bid = int(math.floor(bid * scale))
            ask = int(math.floor(ask * scale))

        bid = max(0, min(int(cfg.max_side_lots), int(bid)))
        ask = max(0, min(int(cfg.max_side_lots), int(ask)))
        return SizedLots(bid_lots=bid, ask_lots=ask)

