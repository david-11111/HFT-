from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from metacog.marketdata.validate import validate_tick_dir


class TestValidateTickReport(unittest.TestCase):
    def test_validate_tick_dir_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rb2505_20250103.csv"
            p.write_text(
                "TradingDay,InstrumentID,UpdateTime,UpdateMillisec,LastPrice,Volume,BidPrice1,BidVolume1,AskPrice1,AskVolume1,AveragePrice,Turnover,OpenInterest,UpperLimitPrice,LowerLimitPrice\n"
                "20250103,rb2505,09:00:00,0,4000,1,3999,1,4001,1,0,40000,0,5000,3000\n"
                "20250103,rb2505,09:00:01,0,4000,2,3999,1,4001,1,0,80005,0,5000,3000\n",
                encoding="utf-8",
            )
            rep = validate_tick_dir(d, max_files=10, max_rows_per_file=0, samples_per_file=1)
            self.assertEqual(rep["files_scanned"], 1)
            self.assertIn("RB", rep["by_product"])
            # Second row implies est price 4000.5 (not on tick_size=1) -> failure
            self.assertGreaterEqual(rep["by_product"]["RB"]["tick_multiple_fail"], 1)


if __name__ == "__main__":
    unittest.main()

