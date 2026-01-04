from __future__ import annotations

from dataclasses import dataclass
import re

from ..errors import ValidationError


_PRODUCT = re.compile(r"^([A-Za-z]+)")


@dataclass(frozen=True, slots=True)
class ContractSpec:
    product: str
    multiplier: float  # contract multiplier in "unit per lot" (e.g., ton/lot, g/lot, barrel/lot)
    tick_size: float | None = None

    def validate(self) -> None:
        if not isinstance(self.product, str) or not self.product:
            raise ValidationError("product must be non-empty str")
        if not isinstance(self.multiplier, (float, int)) or float(self.multiplier) <= 0:
            raise ValidationError("multiplier must be positive float")
        if self.tick_size is not None and (not isinstance(self.tick_size, (float, int)) or float(self.tick_size) <= 0):
            raise ValidationError("tick_size must be positive float|None")


# Mainland China commodity futures core contract specs.
# NOTE: These are used for deterministic validation of tick turnover/volume.
_SPECS: dict[str, ContractSpec] = {
    # SHFE metals
    "AU": ContractSpec(product="AU", multiplier=1000.0, tick_size=0.02),  # g/lot
    "AG": ContractSpec(product="AG", multiplier=15.0, tick_size=1.0),  # kg/lot
    "CU": ContractSpec(product="CU", multiplier=5.0, tick_size=10.0),  # t/lot
    "AL": ContractSpec(product="AL", multiplier=5.0, tick_size=5.0),  # t/lot
    "ZN": ContractSpec(product="ZN", multiplier=5.0, tick_size=5.0),  # t/lot
    "NI": ContractSpec(product="NI", multiplier=1.0, tick_size=10.0),  # t/lot
    "SN": ContractSpec(product="SN", multiplier=1.0, tick_size=10.0),  # t/lot
    "SS": ContractSpec(product="SS", multiplier=5.0, tick_size=5.0),  # t/lot
    "RB": ContractSpec(product="RB", multiplier=10.0, tick_size=1.0),  # t/lot
    "HC": ContractSpec(product="HC", multiplier=10.0, tick_size=1.0),  # t/lot
    # New/variant: cast aluminum alloy (distinct from AL)
    "ALN": ContractSpec(product="ALN", multiplier=10.0, tick_size=1.0),  # t/lot
    # SHFE energy/chemicals
    "FU": ContractSpec(product="FU", multiplier=10.0, tick_size=1.0),
    "LU": ContractSpec(product="LU", multiplier=10.0, tick_size=1.0),
    "BU": ContractSpec(product="BU", multiplier=10.0, tick_size=1.0),
    "RU": ContractSpec(product="RU", multiplier=10.0, tick_size=5.0),
    "BR": ContractSpec(product="BR", multiplier=5.0, tick_size=5.0),
    "NR": ContractSpec(product="NR", multiplier=10.0, tick_size=5.0),
    "SP": ContractSpec(product="SP", multiplier=10.0, tick_size=2.0),
    "OP": ContractSpec(product="OP", multiplier=40.0, tick_size=2.0),
    # INE
    "SC": ContractSpec(product="SC", multiplier=1000.0, tick_size=0.1),  # barrel/lot
    "BC": ContractSpec(product="BC", multiplier=5.0, tick_size=10.0),
    # CZCE (partial)
    "SR": ContractSpec(product="SR", multiplier=10.0, tick_size=1.0),
    "CF": ContractSpec(product="CF", multiplier=5.0, tick_size=5.0),
    "AP": ContractSpec(product="AP", multiplier=10.0, tick_size=1.0),
    "CJ": ContractSpec(product="CJ", multiplier=5.0, tick_size=5.0),
    "MA": ContractSpec(product="MA", multiplier=10.0, tick_size=1.0),
    "FG": ContractSpec(product="FG", multiplier=20.0, tick_size=1.0),
    "SA": ContractSpec(product="SA", multiplier=20.0, tick_size=1.0),
    "UR": ContractSpec(product="UR", multiplier=20.0, tick_size=1.0),
    "SF": ContractSpec(product="SF", multiplier=5.0, tick_size=2.0),
    "SM": ContractSpec(product="SM", multiplier=5.0, tick_size=2.0),
    "ZC": ContractSpec(product="ZC", multiplier=100.0, tick_size=0.2),
    # DCE (partial)
    "C": ContractSpec(product="C", multiplier=10.0, tick_size=1.0),
    "M": ContractSpec(product="M", multiplier=10.0, tick_size=1.0),
    "A": ContractSpec(product="A", multiplier=10.0, tick_size=1.0),
    "B": ContractSpec(product="B", multiplier=10.0, tick_size=1.0),
    "LH": ContractSpec(product="LH", multiplier=16.0, tick_size=5.0),
    "RR": ContractSpec(product="RR", multiplier=10.0, tick_size=1.0),
    "L": ContractSpec(product="L", multiplier=5.0, tick_size=5.0),  # LLDPE often "L"
    "V": ContractSpec(product="V", multiplier=5.0, tick_size=5.0),  # PVC
    "PP": ContractSpec(product="PP", multiplier=5.0, tick_size=5.0),
    "PG": ContractSpec(product="PG", multiplier=20.0, tick_size=1.0),
    "J": ContractSpec(product="J", multiplier=100.0, tick_size=0.5),
    "JM": ContractSpec(product="JM", multiplier=60.0, tick_size=0.5),
    "I": ContractSpec(product="I", multiplier=100.0, tick_size=0.5),
    "JD": ContractSpec(product="JD", multiplier=10.0, tick_size=1.0),
    # Precious metals (as provided; ensure product codes map correctly in your data)
    "PT": ContractSpec(product="PT", multiplier=1000.0, tick_size=5.0),  # g/lot
    "PD": ContractSpec(product="PD", multiplier=1000.0, tick_size=5.0),  # g/lot
}


def product_code_from_instrument_id(instrument_id: str) -> str:
    if not isinstance(instrument_id, str) or not instrument_id.strip():
        raise ValidationError("instrument_id must be non-empty str")
    m = _PRODUCT.match(instrument_id.strip())
    if not m:
        raise ValidationError("cannot parse product code from instrument_id")
    return m.group(1).upper()


def contract_spec_for_instrument(instrument_id: str) -> ContractSpec:
    product = product_code_from_instrument_id(instrument_id)
    spec = _SPECS.get(product)
    if spec is None:
        raise ValidationError(f"unknown product code: {product}")
    spec.validate()
    return spec


def all_contract_specs() -> dict[str, ContractSpec]:
    return dict(_SPECS)

