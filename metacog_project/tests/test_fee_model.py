from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.marketdata.contracts import contract_spec_for_instrument
from metacog.marketmaking.fees import FeeModel, FeeRule, RebateRule


class TestFeeModel(unittest.TestCase):
    def test_rb_percent_fee_with_rebate_ratio(self) -> None:
        # RB: multiplier=10 ton/lot; price=4000 => notional=40000
        # fee rate 0.0002% => 2e-6 => gross fee 0.08? Actually 40000*2e-6 = 0.08
        # User example expects 0.8; that corresponds to 0.002% => 2e-5.
        spec = contract_spec_for_instrument("rb2505")
        price = 4000.0
        model = FeeModel(
            fee=FeeRule(mode="percent_notional", value=2e-5),  # 0.002%
            rebate=RebateRule(mode="ratio_of_fee", value=0.8),
        )
        net = model.net_fee_per_lot(price=price, spec=spec)
        self.assertAlmostEqual(net, 0.16, places=6)

    def test_sc_per_unit_fee(self) -> None:
        # SC: 0.1 yuan/barrel, multiplier=1000 barrel/lot => 100 yuan/lot
        spec = contract_spec_for_instrument("sc2503")
        model = FeeModel(fee=FeeRule(mode="per_unit", value=0.1))
        net = model.net_fee_per_lot(price=70.0, spec=spec)
        self.assertAlmostEqual(net, 100.0, places=6)

    def test_lp_rebate_percent_notional(self) -> None:
        spec = contract_spec_for_instrument("rb2505")
        model = FeeModel(
            fee=FeeRule(mode="percent_notional", value=2e-5),
            rebate=RebateRule(mode="percent_notional", value=1e-6),  # 0.0001%
        )
        net = model.net_fee_per_lot(price=4000.0, spec=spec)
        self.assertGreater(net, 0.0)

    def test_validation(self) -> None:
        spec = contract_spec_for_instrument("rb2505")
        with self.assertRaises(ValidationError):
            FeeRule(mode="nope", value=0.0).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            FeeRule(mode="percent_notional", value=-1).validate()
        with self.assertRaises(ValidationError):
            RebateRule(mode="ratio_of_fee", value=2).validate()
        with self.assertRaises(ValidationError):
            FeeModel(fee=FeeRule(mode="percent_notional", value=1e-5)).net_fee_per_lot(price=0, spec=spec)


if __name__ == "__main__":
    unittest.main()

