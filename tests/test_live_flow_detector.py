import os
import tempfile
import unittest
from live_flow_detector import FlowDetector, OutcomeTracker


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
                detector.add_trade("TEST", "ABCUSDT", ts, 100, 30000, False)
        result = None
        # A burst with a sufficiently large price move and aggressive buying.
        for j in range(12):
            ts = start + 13 * 60_000 + j * 5000
            result = detector.add_trade("TEST", "ABCUSDT", ts, 100 + j * 0.05, 100000, False)
        self.assertIsNotNone(result)
        self.assertEqual(result["event"], "PUMP")
        self.assertGreaterEqual(result["score"], 1)


class OutcomeTrackerTests(unittest.TestCase):
    def test_pump_success_at_five_percent(self):
        with tempfile.TemporaryDirectory() as folder:
            tracker = OutcomeTracker(os.path.join(folder, "state.json"))
            tracker.register({
                "venue": "TEST", "symbol": "ABCUSDT", "event": "PUMP",
                "price": 100.0, "timestamp": 1000.0,
            })
            reports = tracker.on_trade("TEST", "ABCUSDT", 105.0, now=1300.0)
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0]["checkpoint_min"], 5)
            self.assertEqual(reports[0]["verdict"], "SUCCESS")
            self.assertAlmostEqual(reports[0]["change_pct"], 5.0)

    def test_dump_failure_when_price_rises_two_percent(self):
        with tempfile.TemporaryDirectory() as folder:
            tracker = OutcomeTracker(os.path.join(folder, "state.json"))
            tracker.register({
                "venue": "TEST", "symbol": "ABCUSDT", "event": "DUMP",
                "price": 100.0, "timestamp": 2000.0,
            })
            reports = tracker.on_trade("TEST", "ABCUSDT", 102.0, now=2300.0)
            self.assertEqual(reports[0]["verdict"], "FAILURE")


    def test_pump_failure_at_two_percent_drop(self):
        with tempfile.TemporaryDirectory() as folder:
            tracker = OutcomeTracker(os.path.join(folder, "state.json"))
            tracker.register({
                "venue": "TEST", "symbol": "ABCUSDT", "event": "PUMP",
                "price": 100.0, "timestamp": 3000.0,
            })
            reports = tracker.on_trade("TEST", "ABCUSDT", 98.0, now=3300.0)
            self.assertEqual(reports[0]["verdict"], "FAILURE")

    def test_dump_success_at_five_percent_drop(self):
        with tempfile.TemporaryDirectory() as folder:
            tracker = OutcomeTracker(os.path.join(folder, "state.json"))
            tracker.register({
                "venue": "TEST", "symbol": "ABCUSDT", "event": "DUMP",
                "price": 100.0, "timestamp": 4000.0,
            })
            reports = tracker.on_trade("TEST", "ABCUSDT", 95.0, now=4300.0)
            self.assertEqual(reports[0]["verdict"], "SUCCESS")

if __name__ == "__main__":
    unittest.main()
