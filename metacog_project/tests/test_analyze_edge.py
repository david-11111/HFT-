from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from metacog.marketdata.analyze_edge import analyze_edge_file


class TestAnalyzeEdge(unittest.TestCase):
    def test_analyze_edge_sc_one_trade(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sc2503_20250103.csv"
            # SC: multiplier=1000, tick_size=0.1
            # One trade at ask=100.1 (aggressor buy -> maker sell).
            # After tau=1s, mid moves up from 100.05 to 100.15 => maker pnl = 100.1 - 100.15 = -0.05 = -0.5 ticks.
            p.write_text(
                "TradingDay,InstrumentID,UpdateTime,UpdateMillisec,LastPrice,Volume,BidPrice1,BidVolume1,AskPrice1,AskVolume1,AveragePrice,Turnover,OpenInterest,UpperLimitPrice,LowerLimitPrice\n"
                "20250103,sc2503,09:00:00,0,100.1,0,100.0,10,100.1,10,0,0,0,200,0\n"
                "20250103,sc2503,09:00:01,0,100.1,1,100.0,10,100.1,10,0,100100,0,200,0\n"
                "20250103,sc2503,09:00:02,0,100.2,1,100.1,10,100.2,10,0,100100,0,200,0\n",
                encoding="utf-8",
            )
            rep = analyze_edge_file(p, tau_s=1.0, max_rows=0, ewma_alpha=0.2, fee_model=None)
            self.assertEqual(rep["product"], "SC")
            self.assertEqual(rep["counters"]["trades"], 1)
            self.assertEqual(rep["counters"]["classified"], 1)
            self.assertEqual(rep["counters"]["settled"], 1)
            # Exactly one bucket should exist.
            buckets = rep["buckets"]
            self.assertEqual(len(buckets), 1)
            b = list(buckets.values())[0]
            self.assertEqual(b["volume"], 1)
            self.assertAlmostEqual(b["avg_pnl_ticks_per_lot"], -0.5, places=9)


if __name__ == "__main__":
    unittest.main()

