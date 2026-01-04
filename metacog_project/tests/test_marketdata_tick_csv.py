from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.marketdata.contracts import (
    ContractSpec,
    all_contract_specs,
    contract_spec_for_instrument,
    product_code_from_instrument_id,
)
from metacog.marketdata.tick_csv import Tick, compute_delta, iter_deltas, tick_from_row, validate_estimated_trade_price
from metacog.marketdata.tick_csv import is_price_on_tick, validate_tick_multiple


class TestContracts(unittest.TestCase):
    def test_product_code_parsing(self) -> None:
        self.assertEqual(product_code_from_instrument_id("au2504"), "AU")
        self.assertEqual(product_code_from_instrument_id("ALN2506"), "ALN")
        with self.assertRaises(ValidationError):
            product_code_from_instrument_id("")
        with self.assertRaises(ValidationError):
            product_code_from_instrument_id("20250103")

    def test_contract_spec_for_instrument(self) -> None:
        self.assertEqual(contract_spec_for_instrument("au2504").multiplier, 1000.0)
        self.assertEqual(contract_spec_for_instrument("al2505").multiplier, 5.0)
        self.assertEqual(contract_spec_for_instrument("aln2506").multiplier, 10.0)
        with self.assertRaises(ValidationError):
            contract_spec_for_instrument("zz9999")

    def test_contract_spec_validate_and_list(self) -> None:
        with self.assertRaises(ValidationError):
            ContractSpec(product="", multiplier=1.0).validate()
        with self.assertRaises(ValidationError):
            ContractSpec(product="AU", multiplier=0).validate()
        with self.assertRaises(ValidationError):
            ContractSpec(product="AU", multiplier=1.0, tick_size=0).validate()
        specs = all_contract_specs()
        self.assertIn("AU", specs)


class TestTickCsv(unittest.TestCase):
    def _tick(self, *, volume: int, turnover: float, last: float = 627.04) -> Tick:
        return Tick(
            trading_day="20250103",
            instrument_id="au2504",
            update_time="21:00:00",
            update_millisec=0,
            last_price=last,
            volume=volume,
            bid_price1=last - 0.02,
            bid_volume1=1,
            ask_price1=last + 0.02,
            ask_volume1=1,
            average_price=0.0,
            turnover=turnover,
            open_interest=0.0,
            upper_limit_price=686.56,
            lower_limit_price=561.74,
        )

    def test_compute_delta_first_tick_is_reset(self) -> None:
        t = self._tick(volume=10, turnover=1000.0)
        d = compute_delta(None, t)
        self.assertTrue(d.reset)
        self.assertEqual(d.d_volume, 0)

    def test_compute_delta_normal_and_price_estimate(self) -> None:
        # Construct turnovers so that per-lot turnover is last_price * multiplier (AU: 1000g).
        prev = self._tick(volume=50, turnover=50 * 627.04 * 1000.0, last=627.04)
        cur = self._tick(volume=51, turnover=51 * 627.04 * 1000.0, last=627.04)
        d = compute_delta(prev, cur)
        self.assertFalse(d.reset)
        self.assertEqual(d.d_volume, 1)
        # AU multiplier is 1000g/lot, so est price should be close to last
        self.assertIsNotNone(d.est_trade_price)
        assert d.est_trade_price is not None
        self.assertLess(abs(d.est_trade_price - 627.04), 1e-6)

    def test_compute_delta_reset_on_negative_deltas(self) -> None:
        prev = self._tick(volume=100, turnover=2000.0)
        cur = self._tick(volume=10, turnover=1000.0)
        d = compute_delta(prev, cur)
        self.assertTrue(d.reset)

    def test_compute_delta_requires_same_series(self) -> None:
        prev = self._tick(volume=1, turnover=1.0)
        cur = Tick(
            trading_day=prev.trading_day,
            instrument_id="ag2501",
            update_time=prev.update_time,
            update_millisec=prev.update_millisec,
            last_price=prev.last_price,
            volume=prev.volume,
            bid_price1=prev.bid_price1,
            bid_volume1=prev.bid_volume1,
            ask_price1=prev.ask_price1,
            ask_volume1=prev.ask_volume1,
            average_price=prev.average_price,
            turnover=prev.turnover,
            open_interest=prev.open_interest,
            upper_limit_price=prev.upper_limit_price,
            lower_limit_price=prev.lower_limit_price,
        )
        with self.assertRaises(ValidationError):
            compute_delta(prev, cur)

    def test_compute_delta_rejects_cross_day(self) -> None:
        prev = self._tick(volume=1, turnover=1.0)
        cur = Tick(
            trading_day="20250104",
            instrument_id=prev.instrument_id,
            update_time=prev.update_time,
            update_millisec=prev.update_millisec,
            last_price=prev.last_price,
            volume=prev.volume,
            bid_price1=prev.bid_price1,
            bid_volume1=prev.bid_volume1,
            ask_price1=prev.ask_price1,
            ask_volume1=prev.ask_volume1,
            average_price=prev.average_price,
            turnover=prev.turnover,
            open_interest=prev.open_interest,
            upper_limit_price=prev.upper_limit_price,
            lower_limit_price=prev.lower_limit_price,
        )
        with self.assertRaises(ValidationError):
            compute_delta(prev, cur)

    def test_validate_estimated_trade_price(self) -> None:
        prev = self._tick(volume=1, turnover=0.0, last=600.0)
        cur = self._tick(volume=2, turnover=600_000.0, last=600.0)
        d = compute_delta(prev, cur)
        fails = validate_estimated_trade_price(cur, d, max_rel_error_to_last=0.05)
        self.assertEqual(fails, [])

    def test_validate_estimated_trade_price_validation_and_failures(self) -> None:
        prev = self._tick(volume=1, turnover=0.0, last=600.0)
        cur = self._tick(volume=2, turnover=900_000.0, last=600.0)
        d = compute_delta(prev, cur)
        with self.assertRaises(ValidationError):
            validate_estimated_trade_price(cur, d, max_rel_error_to_last=0)
        fails = validate_estimated_trade_price(cur, d, max_rel_error_to_last=0.01)
        self.assertIn("est_trade_price_far_from_last", fails)

    def test_tick_multiple_validation(self) -> None:
        self.assertTrue(is_price_on_tick(100.0, tick_size=1.0))
        self.assertFalse(is_price_on_tick(100.5, tick_size=1.0))
        with self.assertRaises(ValidationError):
            is_price_on_tick(1.0, tick_size=0.0)

        # RB tick_size=1, multiplier=10; craft a delta price of 4000.5 which is invalid tick multiple.
        prev = Tick(
            trading_day="20250103",
            instrument_id="rb2505",
            update_time="09:00:00",
            update_millisec=0,
            last_price=4000.0,
            volume=1,
            bid_price1=3999.0,
            bid_volume1=1,
            ask_price1=4001.0,
            ask_volume1=1,
            average_price=0.0,
            turnover=4000.0 * 10.0,  # 1 lot
            open_interest=0.0,
            upper_limit_price=10000.0,
            lower_limit_price=1.0,
        )
        cur = Tick(
            trading_day="20250103",
            instrument_id="rb2505",
            update_time="09:00:01",
            update_millisec=0,
            last_price=4000.0,
            volume=2,
            bid_price1=3999.0,
            bid_volume1=1,
            ask_price1=4001.0,
            ask_volume1=1,
            average_price=0.0,
            turnover=(4000.0 + 4000.5) * 10.0,  # 2 lots, second lot at 4000.5
            open_interest=0.0,
            upper_limit_price=10000.0,
            lower_limit_price=1.0,
        )
        d = compute_delta(prev, cur)
        self.assertIn("est_trade_price_not_on_tick", validate_tick_multiple(cur, d))

    def test_tick_validate_errors(self) -> None:
        t = self._tick(volume=1, turnover=1.0)
        with self.assertRaises(ValidationError):
            Tick(
                trading_day=t.trading_day,
                instrument_id=t.instrument_id,
                update_time=t.update_time,
                update_millisec=1000,
                last_price=t.last_price,
                volume=t.volume,
                bid_price1=t.bid_price1,
                bid_volume1=t.bid_volume1,
                ask_price1=t.ask_price1,
                ask_volume1=t.ask_volume1,
                average_price=t.average_price,
                turnover=t.turnover,
                open_interest=t.open_interest,
                upper_limit_price=t.upper_limit_price,
                lower_limit_price=t.lower_limit_price,
            ).validate()

    def test_tick_from_row(self) -> None:
        row = {
            "TradingDay": "20250103",
            "InstrumentID": "au2504",
            "UpdateTime": "21:00:00",
            "UpdateMillisec": "500",
            "LastPrice": "627.04",
            "Volume": "51",
            "BidPrice1": "627.04",
            "BidVolume1": "4",
            "AskPrice1": "627.16",
            "AskVolume1": "171",
            "AveragePrice": "627040.0",
            "Turnover": "31979040.0",
            "OpenInterest": "138523.0",
            "UpperLimitPrice": "686.56",
            "LowerLimitPrice": "561.74",
        }
        t = tick_from_row(row)
        self.assertEqual(t.instrument_id, "au2504")
        self.assertEqual(t.update_millisec, 500)
        self.assertEqual(t.volume, 51)

    def test_tick_from_row_rejects_bad_row(self) -> None:
        with self.assertRaises(ValidationError):
            _ = tick_from_row("nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            _ = tick_from_row({"TradingDay": "20250103", "InstrumentID": "au2504", "UpdateMillisec": "bad"})

    def test_iter_deltas(self) -> None:
        ticks = [self._tick(volume=1, turnover=1.0), self._tick(volume=2, turnover=2.0)]
        ds = iter_deltas(ticks)
        self.assertEqual(len(ds), 2)
        self.assertTrue(ds[0].reset)
        self.assertFalse(ds[1].reset)


if __name__ == "__main__":
    unittest.main()
