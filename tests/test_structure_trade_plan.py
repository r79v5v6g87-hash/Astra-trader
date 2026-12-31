import math
import unittest

from signal_bot import structure_trade_levels, timeframe_alignment_ok


class StructureTradePlanTests(unittest.TestCase):
    def setUp(self):
        self.candles = []
        for i in range(80):
            close = 100 + 5 * math.sin(i * 0.55)
            high = close + 1.2
            low = close - 1.2
            self.candles.append([i * 900000, close, high, low, close, 1000])

    def test_long_targets_and_stop_are_swing_based(self):
        plan = structure_trade_levels(self.candles, "BUY", 100.0)
        self.assertIsNotNone(plan)
        self.assertLess(plan["stop_loss"], 100.0)
        self.assertTrue(plan["targets"])
        self.assertTrue(all(level > 100.0 for level in plan["targets"]))
        self.assertEqual(plan["target_basis"], "confirmed_recent_swing_levels")
        self.assertGreaterEqual(plan["stop_distance_atr"], 0.60)
        self.assertLessEqual(plan["stop_distance_atr"], 2.50)

    def test_short_targets_and_stop_are_swing_based(self):
        plan = structure_trade_levels(self.candles, "SELL", 100.0)
        self.assertIsNotNone(plan)
        self.assertGreater(plan["stop_loss"], 100.0)
        self.assertTrue(plan["targets"])
        self.assertTrue(all(level < 100.0 for level in plan["targets"]))
        self.assertGreaterEqual(plan["stop_distance_atr"], 0.60)
        self.assertLessEqual(plan["stop_distance_atr"], 2.50)

    def test_timeframe_alignment_requires_5m_15m_1h(self):
        self.assertTrue(timeframe_alignment_ok("BUY", "BUY", "BUY", "BUY", "WAIT"))
        self.assertFalse(timeframe_alignment_ok("BUY", "BUY", "BUY", "WAIT", "BUY"))
        self.assertFalse(timeframe_alignment_ok("BUY", "BUY", "BUY", "SELL", "BUY"))
        self.assertFalse(timeframe_alignment_ok("BUY", "SELL", "BUY", "BUY", "WAIT"))
        self.assertFalse(timeframe_alignment_ok("SELL", "SELL", "SELL", "SELL", "BUY"))

    def test_insufficient_data_returns_no_plan(self):
        self.assertIsNone(structure_trade_levels(self.candles[:20], "BUY", 100.0))


if __name__ == "__main__":
    unittest.main()
