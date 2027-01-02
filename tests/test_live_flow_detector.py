import unittest
from live_flow_detector import FlowDetector


class FlowDetectorTests(unittest.TestCase):
    def test_ignores_low_volume_move(self):
        detector = FlowDetector()
        start = 1_700_000_000_000
        # Build 13 minutes of baseline notional, then a price impulse.
        for minute in range(13):
            for j in range(8):
                ts = start + minute * 60_000 + j * 1000
                detector.add_trade("TEST", "ABCUSDT", ts, 100, 3000, False)
        result = None
        for j in range(10):
            ts = start + 13 * 60_000 + j * 5000
            result = detector.add_trade("TEST", "ABCUSDT", ts, 100.5, 1000, False)
        self.assertIsNone(result)

    def test_detects_volume_price_and_taker_alignment(self):
        detector = FlowDetector()
        start = 1_700_000_000_000
        for minute in range(13):
            for j in range(8):
                ts = start + minute * 60_000 + j * 1000
                detector.add_trade("TEST", "ABCUSDT", ts, 100, 1000, False)
        result = None
        # A burst with a sufficiently large price move and aggressive buying.
        for j in range(12):
            ts = start + 13 * 60_000 + j * 5000
            result = detector.add_trade("TEST", "ABCUSDT", ts, 100 + j * 0.05, 10000, False)
        self.assertIsNotNone(result)
        self.assertEqual(result["event"], "PUMP")
        self.assertGreaterEqual(result["score"], 1)


if __name__ == "__main__":
    unittest.main()
