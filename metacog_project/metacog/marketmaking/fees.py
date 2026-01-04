from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..errors import ValidationError
from ..marketdata.contracts import ContractSpec


FeeMode = Literal["percent_notional", "per_unit"]
RebateMode = Literal["ratio_of_fee", "percent_notional", "none"]


@dataclass(frozen=True, slots=True)
class FeeRule:
    """Fee rule to compute per-lot fee in currency units."""

    mode: FeeMode
    # percent_notional: fee = price * multiplier * rate
    # per_unit: fee = per_unit_fee * multiplier
    value: float

    def validate(self) -> None:
        if self.mode not in ("percent_notional", "per_unit"):
            raise ValidationError("invalid fee mode")
        if not isinstance(self.value, (float, int)) or float(self.value) < 0:
            raise ValidationError("fee value must be non-negative float")

    def gross_fee_per_lot(self, *, price: float, spec: ContractSpec) -> float:
        self.validate()
        spec.validate()
        if not isinstance(price, (float, int)) or float(price) <= 0:
            raise ValidationError("price must be positive float")
        p = float(price)
        if self.mode == "percent_notional":
            # value is a fraction, e.g. 0.000002 for 0.0002%
            return p * float(spec.multiplier) * float(self.value)
        # per_unit
        return float(self.value) * float(spec.multiplier)


@dataclass(frozen=True, slots=True)
class RebateRule:
    """Rebate rule to compute per-lot rebate in currency units."""

    mode: RebateMode = "none"
    value: float = 0.0

    def validate(self) -> None:
        if self.mode not in ("ratio_of_fee", "percent_notional", "none"):
            raise ValidationError("invalid rebate mode")
        if not isinstance(self.value, (float, int)) or float(self.value) < 0:
            raise ValidationError("rebate value must be non-negative float")
        if self.mode == "ratio_of_fee" and float(self.value) > 1.0:
            raise ValidationError("rebate ratio must be in [0,1]")

    def rebate_per_lot(self, *, price: float, spec: ContractSpec, gross_fee_per_lot: float) -> float:
        self.validate()
        spec.validate()
        if not isinstance(gross_fee_per_lot, (float, int)) or float(gross_fee_per_lot) < 0:
            raise ValidationError("gross_fee_per_lot must be non-negative float")
        if self.mode == "none":
            return 0.0
        if not isinstance(price, (float, int)) or float(price) <= 0:
            raise ValidationError("price must be positive float")
        p = float(price)
        if self.mode == "ratio_of_fee":
            return float(gross_fee_per_lot) * float(self.value)
        # percent_notional: value is a fraction like 0.000001 for 0.0001%
        return p * float(spec.multiplier) * float(self.value)


@dataclass(frozen=True, slots=True)
class FeeModel:
    """Compute net fee_per_lot = gross_fee - rebate, allowing negative (rebate net gain)."""

    fee: FeeRule
    rebate: RebateRule = RebateRule()

    def validate(self) -> None:
        if not isinstance(self.fee, FeeRule):
            raise ValidationError("fee must be FeeRule")
        if not isinstance(self.rebate, RebateRule):
            raise ValidationError("rebate must be RebateRule")
        self.fee.validate()
        self.rebate.validate()

    def net_fee_per_lot(self, *, price: float, spec: ContractSpec) -> float:
        self.validate()
        gross = self.fee.gross_fee_per_lot(price=price, spec=spec)
        rebate = self.rebate.rebate_per_lot(price=price, spec=spec, gross_fee_per_lot=gross)
        return float(gross) - float(rebate)

