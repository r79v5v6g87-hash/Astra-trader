import unittest
from unittest.mock import patch

import telegram_notifier


class AlphaAlertFormatTests(unittest.TestCase):
    @patch("telegram_notifier.send_text", return_value=True)
    def test_alpha_alert_includes_current_price(self, send_text):
        item = {
            "symbol": "STAR",
            "name": "Starpower Network",
            "status": "ALPHA_WATCH",
            "verdict": "RESEARCH_BUY_CANDIDATE",
            "score": 6,
            "price": 0.05123,
            "change_24h_pct": 9.07,
            "volume_24h": 7232824.921,
            "liquidity": 1126338.831,
        }
        self.assertTrue(telegram_notifier.send_alpha_alert(item))
        message = send_text.call_args.args[0]
        self.assertIn("Current price: <code>0.05123</code>", message)
        self.assertIn("24h change: 9.07%", message)


if __name__ == "__main__":
    unittest.main()
