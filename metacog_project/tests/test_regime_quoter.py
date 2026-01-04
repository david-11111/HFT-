from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.marketdata.tick_csv import Tick
from metacog.marketmaking.quoting import DynamicQuoterConfig
from metacog.marketmaking.regime import Regime, RegimeQuoter, RegimeSchedule


class TestRegimeQuoter(unittest.TestCase):
    def _tick(self, *, time_s: str, bid: float, ask: float, bidv: int = 10, askv: int = 10, ms: int = 0) -> Tick:
        mid = 0.5 * (bid + ask)
        return Tick(
            trading_day="20250103",
            instrument_id="au2504",
            update_time=time_s,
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

    def test_schedule_picks_regime_and_applies_link_table(self) -> None:
        open_cfg = DynamicQuoterConfig(improve_min_spread_ticks=4, vol_ewma_threshold=0.0)
        default_cfg = DynamicQuoterConfig(improve_min_spread_ticks=2, vol_ewma_threshold=0.0)
        sched = RegimeSchedule(
            regimes=[Regime(name="open", start_time="09:00:00", end_time="09:30:00", cfg=open_cfg)],
            default_cfg=default_cfg,
            vol_link_table={2: 3.0, 3: 5.0, 4: 6.0},
        )
        q = RegimeQuoter(schedule=sched)

        t_open = self._tick(time_s="09:10:00", bid=100.00, ask=100.10)  # 5 ticks spread
        quote1 = q(t_open, 0)
        # open regime has improve_min_spread_ticks=4 and linked vol threshold 6 ticks, allow improve => inside quotes
        self.assertEqual(quote1.bid, 100.02)
        self.assertEqual(quote1.ask, 100.08)

        t_norm = self._tick(time_s="10:00:00", bid=100.00, ask=100.06)  # 3 ticks spread
        quote2 = q(t_norm, 0)
        # default improve_min_spread_ticks=2, allow improve
        self.assertEqual(quote2.bid, 100.02)
        self.assertEqual(quote2.ask, 100.04)

    def test_overnight_regime_match(self) -> None:
        night_cfg = DynamicQuoterConfig(improve_min_spread_ticks=3, vol_ewma_threshold=0.0)
        sched = RegimeSchedule(
            regimes=[Regime(name="night", start_time="21:00:00", end_time="02:30:00", cfg=night_cfg)],
            default_cfg=DynamicQuoterConfig(improve_min_spread_ticks=99, vol_ewma_threshold=0.0),
            vol_link_table={3: 5.0},
        )
        q = RegimeQuoter(schedule=sched)
        t1 = self._tick(time_s="21:10:00", bid=100.00, ask=100.06)
        t2 = self._tick(time_s="01:10:00", bid=100.00, ask=100.06)
        self.assertEqual(q(t1, 0).bid, 100.02)
        self.assertEqual(q(t2, 0).bid, 100.02)

    def test_time_validation(self) -> None:
        with self.assertRaises(ValidationError):
            Regime(name="x", start_time="xx", end_time="09:30:00", cfg=DynamicQuoterConfig()).validate()


if __name__ == "__main__":
    unittest.main()

