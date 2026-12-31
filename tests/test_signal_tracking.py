import os
import tempfile
import unittest
from unittest.mock import patch

import signal_journal as journal


class SignalOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.temp.name, "state.json")
        self.journal_path = os.path.join(self.temp.name, "signals.jsonl")
        self.state_patch = patch.object(journal, "STATE_PATH", self.state_path)
        self.journal_patch = patch.object(journal, "JOURNAL_PATH", self.journal_path)
        self.state_patch.start()
        self.journal_patch.start()
        self.addCleanup(self.state_patch.stop)
        self.addCleanup(self.journal_patch.stop)
        self.addCleanup(self.temp.cleanup)
        self.signal = {
            "symbol": "BTC/USDT:USDT", "side": "BUY", "entry": 100.0,
            "stop_loss": 90.0, "tp1": 110.0, "tp2": 120.0,
            "tp3": None, "tp4": None, "signal_candle": "1000",
            "signal_candle_ms": 1000,
        }
        self.assertTrue(journal.record_signal(self.signal))

    def candle(self, timestamp, high, low):
        return [timestamp, 100, high, low, 100, 1000]

    def test_no_daily_signal_cap_for_distinct_qualified_setups(self):
        for index in range(2, 9):
            candidate = dict(self.signal)
            candidate["symbol"] = "ALT{}/USDT:USDT".format(index)
            candidate["signal_candle"] = str(1000 + index)
            self.assertTrue(journal.record_signal(candidate))
        self.assertEqual(len(journal.read_state()["active"]), 8)

    def test_targets_are_reported_separately_and_signal_stays_active(self):
        events = journal.update_outcomes(
            self.signal["symbol"], [self.candle(2000, 111, 95)]
        )
        self.assertEqual([event["kind"] for event in events], ["TP1"])
        state = journal.read_state()
        self.assertEqual(len(state["active"]), 1)
        journal.mark_notification_sent(events[0]["event_id"])

        events = journal.update_outcomes(
            self.signal["symbol"], [self.candle(3000, 121, 112)]
        )
        self.assertEqual([event["kind"] for event in events], ["TP2"])
        state = journal.read_state()
        self.assertEqual(len(state["active"]), 0)
        self.assertEqual(state["closed"][0]["status"], "TARGETS_COMPLETE")

    def test_active_tp1_is_not_counted_as_a_resolved_win(self):
        events = journal.update_outcomes(
            self.signal["symbol"], [self.candle(2000, 111, 95)]
        )
        self.assertEqual([event["kind"] for event in events], ["TP1"])
        stats = journal.summary()
        self.assertEqual(stats["active"], 1)
        self.assertEqual(stats["tp1_wins"], 0)
        self.assertEqual(stats["resolved_for_win_rate"], 0)
        self.assertIsNone(stats["win_rate_pct"])

    def test_same_candle_stop_and_target_is_ambiguous(self):
        events = journal.update_outcomes(
            self.signal["symbol"], [self.candle(2000, 111, 89)]
        )
        self.assertEqual([event["kind"] for event in events], ["AMBIGUOUS"])
        self.assertEqual(journal.summary()["ambiguous"], 1)
        self.assertEqual(journal.summary()["all_targets_hit"], 0)

    def test_stop_after_first_target_is_reported_as_stopped(self):
        first = journal.update_outcomes(
            self.signal["symbol"], [self.candle(2000, 111, 95)]
        )
        journal.mark_notification_sent(first[0]["event_id"])
        events = journal.update_outcomes(
            self.signal["symbol"], [self.candle(3000, 112, 89)]
        )
        self.assertEqual([event["kind"] for event in events], ["STOPPED"])
        self.assertEqual(events[0]["targets_already_hit"], [1])


if __name__ == "__main__":
    unittest.main()
