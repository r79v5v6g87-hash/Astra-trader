import unittest

from entry_quality import evaluate_entry_quality


def make_candles(closes, final_open=None, final_low=None, final_high=None):
    rows = []
    for i, close in enumerate(closes):
        open_price = close - 0.1
        high = close + 0.2
        low = close - 0.2
        if i == len(closes) - 1:
            if final_open is not None:
                open_price = final_open
            if final_low is not None:
                low = final_low
            if final_high is not None:
                high = final_high
        rows.append([i * 300000, open_price, high, low, close, 1000])
    return rows


class EntryQualityTests(unittest.TestCase):
    def test_rejects_invalid_direction(self):
        self.assertFalse(evaluate_entry_quality([], "HOLD")["ok"])

    def test_rejects_insufficient_history(self):
        self.assertEqual(
            evaluate_entry_quality(make_candles([100.0] * 10), "BUY")["reason"],
            "insufficient_5m_entry_history",
        )

    def test_rejects_overextended_long(self):
        closes = [100.0 + i * 0.05 for i in range(39)] + [110.0]
        result = evaluate_entry_quality(make_candles(closes, final_open=108.0), "BUY")
        self.assertFalse(result["ok"])
        self.assertIn(result["reason"], {
            "5m_entry_overextended_from_ema20", "5m_entry_impulse_chase"
        })

    def test_accepts_directional_ema_retest_long(self):
        closes = [100.0] * 38 + [99.9, 100.1]
        candles = make_candles(closes, final_open=99.8, final_low=99.7, final_high=100.2)
        result = evaluate_entry_quality(candles, "BUY")
        self.assertTrue(result["ok"], result)

    def test_accepts_directional_ema_retest_short(self):
        closes = [100.0] * 38 + [100.1, 99.9]
        candles = make_candles(closes, final_open=100.2, final_low=99.8, final_high=100.3)
        result = evaluate_entry_quality(candles, "SELL")
        self.assertTrue(result["ok"], result)


