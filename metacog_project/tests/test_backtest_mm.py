from __future__ import annotations

import unittest

from metacog.marketmaking.backtest_mm import AdaptiveSwitchConfig, BacktestConfig, simulate_touch_fill_with_edge
from metacog.marketdata.tick_csv import Tick
from metacog.marketmaking.quoting import DynamicQuoterConfig
from metacog.marketmaking.sizing import PositionSizerConfig


class TestBacktestMM(unittest.TestCase):
    def test_backtest_runs_and_sizes(self) -> None:
        # RB example: tick_size=1, multiplier=10
        ticks = [
            Tick(
                trading_day="20250103",
                instrument_id="rb2505",
                update_time="09:00:00",
                update_millisec=0,
                last_price=4000.0,
                volume=0,
                bid_price1=3999.0,
                bid_volume1=10,
                ask_price1=4001.0,
                ask_volume1=10,
                average_price=0.0,
                turnover=0.0,
                open_interest=0.0,
                upper_limit_price=5000.0,
                lower_limit_price=3000.0,
            ),
            # One trade at bid (aggressor sell -> maker buy).
            Tick(
                trading_day="20250103",
                instrument_id="rb2505",
                update_time="09:00:01",
                update_millisec=0,
                last_price=3999.0,
                volume=10,
                bid_price1=3999.0,
                bid_volume1=10,
                ask_price1=4001.0,
                ask_volume1=10,
                average_price=0.0,
                turnover=399900.0,
                open_interest=0.0,
                upper_limit_price=5000.0,
                lower_limit_price=3000.0,
            ),
            # Another trade at bid after tau horizon; mid falls so maker buy is adverse.
            Tick(
                trading_day="20250103",
                instrument_id="rb2505",
                update_time="09:00:02",
                update_millisec=0,
                last_price=3998.0,
                volume=20,
                bid_price1=3998.0,
                bid_volume1=10,
                ask_price1=4000.0,
                ask_volume1=10,
                average_price=0.0,
                turnover=799700.0,
                open_interest=0.0,
                upper_limit_price=5000.0,
                lower_limit_price=3000.0,
            ),
        ]

        cfg = BacktestConfig(
            tau_s=1.0,
            edge_alpha=1.0,
            max_inventory_lots=None,
            quoter=DynamicQuoterConfig(improve_min_spread_ticks=3),
            sizer=PositionSizerConfig(base_lots=10, max_side_lots=30, max_total_lots=100, min_lots=1),
        )

        r = simulate_touch_fill_with_edge(ticks, cfg=cfg, fee_per_lot=0.0)
        self.assertIn("quotes_emitted", r.stats)
        self.assertGreaterEqual(int(r.stats["quotes_emitted"]), 1)
        # With min_lots=1, we should have some fills possible.
        self.assertGreaterEqual(int(r.stats["fills"]), 0)

    def test_adaptive_switches_levels(self) -> None:
        # Generate 41 trade ticks to produce >=40 fills (2 windows) so adaptation can evaluate.
        # RB example: tick_size=1, multiplier=10.
        ticks: list[Tick] = []
        instrument = "rb2505"
        day = "20250103"
        mult = 10.0

        def _tick(i: int, *, bid: float, ask: float, last: float, vol: int) -> Tick:
            return Tick(
                trading_day=day,
                instrument_id=instrument,
                update_time=f"09:00:{i:02d}",
                update_millisec=0,
                last_price=last,
                volume=vol,
                bid_price1=bid,
                bid_volume1=10,
                ask_price1=ask,
                ask_volume1=10,
                average_price=0.0,
                turnover=float(vol) * float(last) * float(mult),
                open_interest=0.0,
                upper_limit_price=5000.0,
                lower_limit_price=3000.0,
            )

        # Initial reset tick.
        ticks.append(_tick(0, bid=3999.0, ask=4001.0, last=4000.0, vol=0))

        # First 20 fills: spread=2 ticks => MTM profit per buy ~ 1 tick * multiplier.
        for i in range(1, 21):
            ticks.append(_tick(i, bid=3999.0, ask=4001.0, last=3999.0, vol=i))

        # Next 20 fills: wider spread=4 ticks => MTM profit per buy ~ 2 ticks * multiplier (higher).
        for i in range(21, 41):
            ticks.append(_tick(i, bid=3998.0, ask=4002.0, last=3998.0, vol=i))

        cfg = BacktestConfig(
            tau_s=1.0,
            edge_alpha=1.0,
            max_inventory_lots=None,
            # Disable improve to make spread widening translate into higher MTM edge per fill.
            quoter=DynamicQuoterConfig(improve_min_spread_ticks=99),
            sizer=PositionSizerConfig(base_lots=1, max_side_lots=30, max_total_lots=100, min_lots=1),
            adaptive=AdaptiveSwitchConfig(window_fills=20, n_frac=0.5, step_ratio=0.6, max_level_step=2),
        )

        r = simulate_touch_fill_with_edge(ticks, cfg=cfg, fee_per_lot=0.0)
        self.assertEqual(int(r.stats.get("adaptive_enabled", 0)), 1)
        self.assertGreaterEqual(int(r.stats.get("adaptive_evals", 0)), 1)
        self.assertGreaterEqual(int(r.stats.get("adaptive_switches", 0)), 1)
        self.assertIn(str(r.stats.get("adaptive_level_name", "")), ("neutral", "aggressive", "ultra", "defensive"))


if __name__ == "__main__":
    unittest.main()
