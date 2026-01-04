from __future__ import annotations

import unittest

from metacog.marketmaking.edge_signal import MarkToMidEdgeEstimator
from metacog.marketmaking.sizing import PositionSizer, PositionSizerConfig
from metacog.marketmaking.touch_fill import Quote, simulate_touch_fill
from metacog.marketdata.tick_csv import Tick


class TestSizingAndEdgeSignal(unittest.TestCase):
    def test_position_sizer_caps_and_bias(self) -> None:
        s = PositionSizer(
            PositionSizerConfig(
                base_lots=20,
                max_side_lots=30,
                max_total_lots=100,
                edge_ref_ticks=0.2,
                max_edge_mult=3.0,
                k_pos=0.05,
                k_vol=0.0,
                min_lots=0,
            )
        )
        # Strong positive edge => capped at max_side_lots.
        out0 = s.size(edge_ticks=1.0, net_pos_lots=0, vol_ewma_ticks=0.0)
        self.assertEqual(out0.bid_lots, 30)
        self.assertEqual(out0.ask_lots, 30)
        # Long inventory => bid reduced, ask not reduced.
        out1 = s.size(edge_ticks=1.0, net_pos_lots=20, vol_ewma_ticks=0.0)
        self.assertLess(out1.bid_lots, out0.bid_lots)
        self.assertLessEqual(out1.ask_lots, out0.ask_lots)
        self.assertGreaterEqual(out1.ask_lots, out1.bid_lots)

    def test_edge_estimator_updates_after_tau(self) -> None:
        # SC tick_size=0.1; a buy aggressor at ask=100.1 => maker sell at 100.1
        # After tau, mid moves up to 100.15 => pnl ticks = (100.1-100.15)/0.1 = -0.5
        est = MarkToMidEdgeEstimator(tau_s=1.0, alpha=1.0, spec=None)
        t0 = Tick(
            trading_day="20250103",
            instrument_id="sc2503",
            update_time="09:00:00",
            update_millisec=0,
            last_price=100.1,
            volume=0,
            bid_price1=100.0,
            bid_volume1=10,
            ask_price1=100.1,
            ask_volume1=10,
            average_price=0.0,
            turnover=0.0,
            open_interest=0.0,
            upper_limit_price=200.0,
            lower_limit_price=0.0,
        )
        t1 = Tick(
            trading_day="20250103",
            instrument_id="sc2503",
            update_time="09:00:01",
            update_millisec=0,
            last_price=100.1,
            volume=1,
            bid_price1=100.0,
            bid_volume1=10,
            ask_price1=100.1,
            ask_volume1=10,
            average_price=0.0,
            turnover=100100.0,
            open_interest=0.0,
            upper_limit_price=200.0,
            lower_limit_price=0.0,
        )
        t2 = Tick(
            trading_day="20250103",
            instrument_id="sc2503",
            update_time="09:00:02",
            update_millisec=0,
            last_price=100.2,
            volume=1,
            bid_price1=100.1,
            bid_volume1=10,
            ask_price1=100.2,
            ask_volume1=10,
            average_price=0.0,
            turnover=100100.0,
            open_interest=0.0,
            upper_limit_price=200.0,
            lower_limit_price=0.0,
        )
        est.observe_tick(t0, time_s=0.0)
        est.observe_tick(t1, time_s=1.0)
        # Not settled yet (tau=1, fill at t=1 settles at t=2); score still 0.
        self.assertEqual(est.score_ticks("nonexistent"), 0.0)
        est.observe_tick(t2, time_s=2.0)
        # There should be at least one bucket stat now with ewma_pnl_ticks ~ -0.5.
        found = False
        for st in est._stats.values():  # type: ignore[attr-defined]
            if abs(float(st.ewma_pnl_ticks) + 0.5) < 1e-9:
                found = True
                break
        self.assertTrue(found)

    def test_touch_fill_respects_quote_sizes(self) -> None:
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
            # delta volume=10, last_price<=bid => buy trigger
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
        ]

        def qfn(_tick: Tick, _inv: int) -> Quote:
            return Quote(bid=3999.0, ask=4001.0, bid_lots=7, ask_lots=7)

        res = simulate_touch_fill(ticks, quote_fn=qfn, fee_per_lot=0.0, max_inventory_lots=None)
        self.assertEqual(len(res.fills), 1)
        self.assertEqual(res.fills[0].side, "buy")
        self.assertEqual(res.fills[0].lots, 7)

    def test_touch_fill_inventory_cap_scales(self) -> None:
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
        ]

        def qfn(_tick: Tick, _inv: int) -> Quote:
            return Quote(bid=3999.0, ask=4001.0, bid_lots=10, ask_lots=10)

        res = simulate_touch_fill(ticks, quote_fn=qfn, fee_per_lot=0.0, max_inventory_lots=5)
        self.assertEqual(len(res.fills), 1)
        self.assertEqual(res.fills[0].lots, 5)


if __name__ == "__main__":
    unittest.main()
