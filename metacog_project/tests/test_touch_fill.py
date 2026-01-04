from __future__ import annotations

import unittest

from metacog.errors import ValidationError
from metacog.marketdata.tick_csv import Tick
from metacog.marketmaking.touch_fill import Quote, simulate_touch_fill


class TestTouchFill(unittest.TestCase):
    def _tick(
        self,
        *,
        last: float,
        bid: float,
        ask: float,
        vol: int,
        turnover: float,
        ms: int,
        instrument: str = "au2504",
    ) -> Tick:
        return Tick(
            trading_day="20250103",
            instrument_id=instrument,
            update_time="21:00:00",
            update_millisec=ms,
            last_price=last,
            volume=vol,
            bid_price1=bid,
            bid_volume1=10,
            ask_price1=ask,
            ask_volume1=10,
            average_price=0.0,
            turnover=turnover,
            open_interest=0.0,
            upper_limit_price=10000.0,
            lower_limit_price=1.0,
        )

    def test_buy_then_sell_spread_capture(self) -> None:
        # AU multiplier=1000. We simulate one buy at 100.00 and one sell at 100.02.
        ticks = [
            self._tick(last=100.01, bid=100.00, ask=100.02, vol=100, turnover=0.0, ms=0),
            # trade hits our bid (last <= bid) with positive dV
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=101, turnover=101 * 100.00 * 1000.0, ms=1),
            # later trade lifts our ask (last >= ask)
            self._tick(last=100.02, bid=100.00, ask=100.02, vol=102, turnover=102 * 100.02 * 1000.0, ms=2),
        ]

        def quote_fn(t: Tick, inv: int) -> Quote:
            return Quote(bid=100.00, ask=100.02)

        out = simulate_touch_fill(ticks, quote_fn=quote_fn)
        self.assertEqual([f.side for f in out.fills], ["buy", "sell"])
        self.assertEqual(out.inventory_lots, 0)
        self.assertAlmostEqual(out.pnl, (100.02 - 100.00) * 1000.0, places=6)

    def test_no_fill_when_no_trade_volume_change(self) -> None:
        ticks = [
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=10, turnover=0.0, ms=0),
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=10, turnover=0.0, ms=1),
        ]

        def quote_fn(t: Tick, inv: int) -> Quote:
            return Quote(bid=100.00, ask=100.02)

        out = simulate_touch_fill(ticks, quote_fn=quote_fn)
        self.assertEqual(out.fills, [])

    def test_reset_on_negative_delta(self) -> None:
        ticks = [
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=10, turnover=1000.0, ms=0),
            # volume reset
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=1, turnover=10.0, ms=1),
        ]

        def quote_fn(t: Tick, inv: int) -> Quote:
            return Quote(bid=100.00, ask=100.02)

        out = simulate_touch_fill(ticks, quote_fn=quote_fn)
        self.assertEqual(out.fills, [])

    def test_inventory_cap_blocks_fills(self) -> None:
        ticks = [
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=10, turnover=0.0, ms=0),
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=11, turnover=100.00 * 11 * 1000.0, ms=1),
            self._tick(last=100.00, bid=100.00, ask=100.02, vol=12, turnover=100.00 * 12 * 1000.0, ms=2),
        ]

        def quote_fn(t: Tick, inv: int) -> Quote:
            return Quote(bid=100.00, ask=100.02)

        out = simulate_touch_fill(ticks, quote_fn=quote_fn, max_inventory_lots=1)
        self.assertEqual(len(out.fills), 1)
        self.assertEqual(out.inventory_lots, 1)

    def test_validation(self) -> None:
        with self.assertRaises(ValidationError):
            _ = simulate_touch_fill([], quote_fn=lambda t, inv: Quote(bid=1.0, ask=2.0))

        ticks = [
            self._tick(last=1.5, bid=1.0, ask=2.0, vol=1, turnover=0.0, ms=0),
            self._tick(last=1.0, bid=1.0, ask=2.0, vol=2, turnover=2 * 1.0 * 1000.0, ms=1),
        ]
        with self.assertRaises(ValidationError):
            _ = simulate_touch_fill(ticks, quote_fn="nope")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            _ = simulate_touch_fill(ticks, quote_fn=lambda t, inv: Quote(bid=2.0, ask=1.0))
        with self.assertRaises(ValidationError):
            _ = simulate_touch_fill(ticks, quote_fn=lambda t, inv: Quote(bid=1.0, ask=2.0), max_inventory_lots=0)


if __name__ == "__main__":
    unittest.main()
