import os
import tempfile
import unittest

import market_watch_journal as journal


class MarketWatchJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = journal.PATH
        journal.PATH = os.path.join(self.temp_dir.name, "outcomes.json")

    def tearDown(self):
        journal.PATH = self.old_path
        self.temp_dir.cleanup()

    def test_alert_candle_cannot_confirm_itself(self):
        journal.record_watch({
            "symbol": "TEST/USDT", "direction": "UP",
            "status": "PUMP_PREWATCH", "score": 2,
            "candle_timestamp": 900000, "price": 100.0,
        })
        candles = [
            [900000, 100, 104, 99, 103, 1000],  # alert candle itself
            [1800000, 103, 103.5, 100, 100.5, 1000],
        ]
        events = journal.evaluate_watches("TEST/USDT", candles)
        self.assertFalse(any(e.get("kind") == "CONFIRMED" for e in events))

    def test_later_closed_candle_can_confirm_alert(self):
        journal.record_watch({
            "symbol": "TEST/USDT", "direction": "UP",
            "status": "PUMP_PREWATCH", "score": 2,
            "candle_timestamp": 900000, "price": 100.0,
        })
        candles = [
            [900000, 100, 104, 99, 103, 1000],
            [1800000, 100.5, 107, 100, 106.5, 1200],
        ]
        events = journal.evaluate_watches("TEST/USDT", candles)
        confirmations = [e for e in events if e.get("kind") == "CONFIRMED"]
        self.assertEqual(len(confirmations), 1)
        self.assertEqual(confirmations[0]["verdict"], "SUCCESS")


if __name__ == "__main__":
    unittest.main()
