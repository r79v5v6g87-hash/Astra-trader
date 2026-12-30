import unittest
import pandas as pd
from market_watch import analyze_market_watch


class MarketWatchTests(unittest.TestCase):
    def make_candles(self, direction):
        rows = []
        price = 100.0
        for i in range(35):
            move = 0.0005
            volume = 1000.0
            if i == 34:
                move = 0.045 if direction == "up" else -0.045
                volume = 5000.0
            open_price = price
            close = price * (1 + move)
            high = max(open_price, close) * 1.002
            low = min(open_price, close) * 0.998
            rows.append([i * 900000, open_price, high, low, close, volume])
            price = close
        return rows

    def test_pump_watch_uses_price_and_volume(self):
        result = analyze_market_watch(self.make_candles("up"), "TEST/USDT")
        self.assertIsNotNone(result)
        self.assertIn("PUMP", result["status"])
        self.assertGreaterEqual(result["volume_ratio"], 1.8)

    def test_dump_watch_uses_price_and_volume(self):
        result = analyze_market_watch(self.make_candles("down"), "TEST/USDT")
        self.assertIsNotNone(result)
        self.assertIn("DUMP", result["status"])

    def test_quiet_market_does_not_alert(self):
        rows = [[i * 900000, 100, 100.1, 99.9, 100.02, 1000] for i in range(35)]
        self.assertIsNone(analyze_market_watch(rows, "QUIET/USDT"))


if __name__ == "__main__":
    unittest.main()
