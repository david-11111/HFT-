from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest

from metacog.marketdata.validate_fee import validate_fee_dir


class TestValidateFeeReport(unittest.TestCase):
    def test_validate_fee_dir_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tick_dir = Path(d) / "ticks"
            tick_dir.mkdir()

            p = tick_dir / "rb2505_20250103.csv"
            p.write_text(
                "TradingDay,InstrumentID,UpdateTime,UpdateMillisec,LastPrice,Volume,BidPrice1,BidVolume1,AskPrice1,AskVolume1,AveragePrice,Turnover,OpenInterest,UpperLimitPrice,LowerLimitPrice\n"
                "20250103,rb2505,09:00:00,0,4000,0,3999,1,4001,1,0,0,0,5000,3000\n"
                "20250103,rb2505,09:00:01,0,4000,3,3999,1,4001,1,0,120000,0,5000,3000\n",
                encoding="utf-8",
            )

            cfg_path = Path(d) / "fees.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "products": {
                            "RB": {
                                "fee": {"mode": "percent_notional", "value": 2e-5},
                                "rebate": {"mode": "ratio_of_fee", "value": 0.8},
                                "fee_per_lot": 0.16,
                            }
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            rep = validate_fee_dir(
                tick_dir,
                fee_config_path=cfg_path,
                max_files=10,
                max_rows_per_file=0,
                samples_per_file=2,
                static_samples=10,
                static_seed=123,
            )

            self.assertEqual(rep["files_scanned"], 1)
            by_product = rep["by_product"]["RB"]
            self.assertEqual(by_product["counters"]["missing_fee_config"], 0)
            self.assertEqual(by_product["counters"]["fee_per_lot_mismatch"], 0)

            totals = by_product["totals"]
            self.assertEqual(totals["volume"], 3)
            self.assertAlmostEqual(totals["gross_fee"], 2.4, places=9)
            self.assertAlmostEqual(totals["rebate"], 1.92, places=9)
            self.assertAlmostEqual(totals["net_fee"], 0.48, places=9)
            self.assertAlmostEqual(totals["avg_net_fee_per_lot"], 0.16, places=9)

            static = [x for x in rep["static"] if x.get("product") == "RB"][0]
            self.assertEqual(static["fee_per_lot_mismatch"], 0)
            self.assertAlmostEqual(static["net_fee_per_lot"]["mean"], 0.16, places=9)

    def test_validate_fee_missing_config(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tick_dir = Path(d) / "ticks"
            tick_dir.mkdir()

            p = tick_dir / "au2504_20250103.csv"
            p.write_text(
                "TradingDay,InstrumentID,UpdateTime,UpdateMillisec,LastPrice,Volume,BidPrice1,BidVolume1,AskPrice1,AskVolume1,AveragePrice,Turnover,OpenInterest,UpperLimitPrice,LowerLimitPrice\n"
                "20250103,au2504,09:00:00,0,480,0,479.98,1,480.02,1,0,0,0,600,300\n"
                "20250103,au2504,09:00:01,0,480,1,479.98,1,480.02,1,0,480000,0,600,300\n",
                encoding="utf-8",
            )

            cfg_path = Path(d) / "fees.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "products": {
                            "RB": {
                                "fee": {"mode": "percent_notional", "value": 2e-5},
                                "rebate": {"mode": "ratio_of_fee", "value": 0.8},
                            }
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            rep = validate_fee_dir(tick_dir, fee_config_path=cfg_path, max_files=10, max_rows_per_file=0)
            by_product = rep["by_product"]["AU"]
            self.assertEqual(by_product["counters"]["missing_fee_config"], 1)


if __name__ == "__main__":
    unittest.main()

