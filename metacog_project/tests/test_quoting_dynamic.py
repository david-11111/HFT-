from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.marketdata.tick_csv import Tick
from metacog.marketmaking.quoting import DynamicQuoter, DynamicQuoterConfig


class TestDynamicQuoter(unittest.TestCase):
    def _tick(self, *, bid: float, ask: float, bidv: int = 10, askv: int = 10, ms: int = 0) -> Tick:
        mid = 0.5 * (bid + ask)
        return Tick(
            trading_day="20250103",
            instrument_id="au2504",
            update_time="21:00:00",
            update_millisec=ms,
            last_price=mid,
            volume=1,
            bid_price1=bid,
            bid_volume1=bidv,
            ask_price1=ask,
            ask_volume1=askv,
            average_price=0.0,
            turnover=0.0,
            open_interest=0.0,
            upper_limit_price=10000.0,
            lower_limit_price=1.0,
        )

    def test_join_best_when_spread_too_small(self) -> None:
        q = DynamicQuoter(cfg=DynamicQuoterConfig(improve_min_spread_ticks=3))
        t = self._tick(bid=100.00, ask=100.02)  # AU tick=0.02, spread=1 tick
        quote = q(t, 0)
        self.assertEqual(quote.bid, 100.00)
        self.assertEqual(quote.ask, 100.02)

    def test_improve_one_tick_when_spread_large(self) -> None:
        q = DynamicQuoter(cfg=DynamicQuoterConfig(improve_min_spread_ticks=3, imbalance_abs_threshold=1.0))
        t = self._tick(bid=100.00, ask=100.06)  # 3 ticks spread
        quote = q(t, 0)
        # improve inside by 1 tick on both sides
        self.assertEqual(quote.bid, 100.02)
        self.assertEqual(quote.ask, 100.04)

    def test_imbalance_blocks_improve(self) -> None:
        q = DynamicQuoter(cfg=DynamicQuoterConfig(improve_min_spread_ticks=3, imbalance_abs_threshold=0.2))
        # strong bid imbalance -> do not improve
        t = self._tick(bid=100.00, ask=100.06, bidv=100, askv=1)
        quote = q(t, 0)
        self.assertEqual(quote.bid, 100.00)
        self.assertEqual(quote.ask, 100.06)

    def test_volatility_blocks_improve(self) -> None:
        q = DynamicQuoter(cfg=DynamicQuoterConfig(improve_min_spread_ticks=3, vol_ewma_threshold=0.01, vol_ewma_alpha=1.0, imbalance_abs_threshold=1.0))
        # First tick seeds mid, second tick jumps a lot -> vol_ewma high
        _ = q(self._tick(bid=100.00, ask=100.06, ms=0), 0)
        quote = q(self._tick(bid=101.00, ask=101.06, ms=1), 0)
        # join best due to high vol
        self.assertEqual(quote.bid, 101.00)
        self.assertEqual(quote.ask, 101.06)

    def test_inventory_skew_shifts_quotes(self) -> None:
        q = DynamicQuoter(cfg=DynamicQuoterConfig(improve_min_spread_ticks=3, imbalance_abs_threshold=1.0, inventory_skew_ticks_per_lot=1.0))
        t = self._tick(bid=100.00, ask=100.06)
        # inv>0 shifts down by 1 tick (0.02)
        quote = q(t, 1)
        self.assertAlmostEqual(quote.bid, 100.00, places=6)  # improved bid 100.02 - 0.02
        self.assertAlmostEqual(quote.ask, 100.02, places=6)  # improved ask 100.04 - 0.02

    def test_config_validation(self) -> None:
        with self.assertRaises(ValidationError):
            DynamicQuoterConfig(improve_min_spread_ticks=0).validate()
        with self.assertRaises(ValidationError):
            DynamicQuoterConfig(vol_ewma_alpha=0).validate()
        with self.assertRaises(ValidationError):
            DynamicQuoterConfig(imbalance_abs_threshold=2).validate()


if __name__ == "__main__":
    unittest.main()

