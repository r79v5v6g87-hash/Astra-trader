import unittest

import pandas as pd

from strategies import detect_smc


def base_frame(size=35):
    rows = []
    for i in range(size):
        rows.append({
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1000.0,
            "atr": 2.0,
            "body_ratio": 0.0,
            "volume_ratio": 1.0,
            "close_position": 0.5,
            "bullish_bos": False,
            "bearish_bos": False,
        })
    return pd.DataFrame(rows)


class SMCConfirmationTests(unittest.TestCase):
    def test_bullish_fvg_only_scores_after_directional_retest(self):
        frame = base_frame()
        frame.loc[18, ["high", "low"]] = [101.0, 99.0]
        frame.loc[19, ["open", "high", "low", "close"]] = [100.0, 106.0, 99.0, 105.0]
        frame.loc[19, ["body_ratio", "volume_ratio"]] = [0.75, 1.5]
        frame.loc[20, ["open", "high", "low", "close"]] = [104.0, 106.0, 103.0, 105.0]
        frame.loc[21, ["open", "high", "low", "close"]] = [103.0, 105.0, 102.0, 104.0]

        result = detect_smc(frame)
        self.assertFalse(bool(result.loc[20, "bullish_fvg"]))
        self.assertTrue(bool(result.loc[21, "bullish_fvg"]))
        self.assertAlmostEqual(float(result.loc[21, "bullish_fvg_low"]), 101.0)
        self.assertAlmostEqual(float(result.loc[21, "bullish_fvg_high"]), 103.0)

    def test_bullish_liquidity_sweep_needs_follow_through_displacement(self):
        frame = base_frame()
        frame.loc[20, ["open", "high", "low", "close"]] = [99.5, 101.0, 97.0, 100.0]
        frame.loc[20, "close_position"] = 0.75
        frame.loc[21, ["open", "high", "low", "close"]] = [100.0, 103.0, 99.5, 102.0]
        frame.loc[21, ["body_ratio", "volume_ratio"]] = [0.70, 1.4]

        result = detect_smc(frame)
        self.assertFalse(bool(result.loc[20, "bullish_sweep"]))
        self.assertTrue(bool(result.loc[21, "bullish_sweep"]))

    def test_equal_low_liquidity_sweep_requires_close_back_above_pool(self):
        frame = base_frame(size=40)
        frame.loc[5, "low"] = 98.8
        frame.loc[12, "low"] = 98.9
        frame.loc[25, ["open", "high", "low", "close"]] = [99.2, 101.0, 98.4, 100.2]
        frame.loc[25, "close_position"] = 0.80

        result = detect_smc(frame)
        self.assertTrue(bool(result.loc[25, "bullish_equal_low_sweep"]))

    def test_equal_high_liquidity_sweep_requires_close_back_below_pool(self):
        frame = base_frame(size=40)
        frame.loc[5, "high"] = 101.2
        frame.loc[12, "high"] = 101.1
        frame.loc[25, ["open", "high", "low", "close"]] = [100.8, 101.6, 99.0, 99.8]
        frame.loc[25, "close_position"] = 0.20

        result = detect_smc(frame)
        self.assertTrue(bool(result.loc[25, "bearish_equal_high_sweep"]))

    def test_fully_invalidated_fvg_is_not_confirmed(self):
        frame = base_frame()
        frame.loc[18, ["high", "low"]] = [101.0, 99.0]
        frame.loc[19, ["open", "high", "low", "close"]] = [100.0, 106.0, 99.0, 105.0]
        frame.loc[19, ["body_ratio", "volume_ratio"]] = [0.75, 1.5]
        frame.loc[20, ["open", "high", "low", "close"]] = [104.0, 106.0, 103.0, 105.0]
        frame.loc[21, ["open", "high", "low", "close"]] = [102.0, 103.0, 99.0, 100.0]
        frame.loc[22, ["open", "high", "low", "close"]] = [100.0, 103.0, 99.0, 102.0]

        result = detect_smc(frame)
        self.assertFalse(bool(result.loc[22, "bullish_fvg"]))


if __name__ == "__main__":
    unittest.main()
