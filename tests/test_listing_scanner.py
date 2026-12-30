import unittest
from unittest.mock import patch

import listing_scanner


class ListingScannerTests(unittest.TestCase):
    @patch("listing_scanner._request_articles")
    def test_only_recent_style_spot_listing_announcements_are_returned(self, request):
        request.return_value = [
            {"id": 1, "code": "abc123", "title": "Binance Will List Example (EXM)", "releaseDate": 1798650000000},
            {"id": 2, "code": "fut123", "title": "Binance Futures Will Launch EXM Perpetual", "releaseDate": 1798650000000},
            {"id": 3, "code": "pair1", "title": "Binance Adds EXM/USDT Trading Pair", "releaseDate": 1798650000000},
            {"id": 4, "code": "", "title": "Binance Will List Missing Code", "releaseDate": 1798650000000},
        ]
        rows = listing_scanner.fetch_listing_announcements(limit=10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "1")
        self.assertIn("/abc123", rows[0]["url"])
        self.assertEqual(rows[0]["status"], "UPCOMING LISTING ANNOUNCEMENT")

    def test_empty_catalog_is_valid(self):
        with patch("listing_scanner._request_articles", return_value=[]):
            self.assertEqual(listing_scanner.fetch_listing_announcements(), [])


if __name__ == "__main__":
    unittest.main()
