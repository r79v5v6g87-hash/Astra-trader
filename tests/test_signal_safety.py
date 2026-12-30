import unittest
from intelligence_scanner import score_alpha_token,load_verified_events
from news_scanner import score_news,format_market_brief\nfrom listing_scanner import is_recent_listing

class SafetyTests(unittest.TestCase):
    def test_extended_token_is_not_promoted_as_entry(self):
        result=score_alpha_token({"percentChange24h":"42","volume24h":"2000000","liquidity":"300000"})
        self.assertIn("avoid chasing"," ".join(result["warnings"]))
    def test_missing_data_is_flagged(self):
        self.assertTrue(score_alpha_token({"symbol":"UNKNOWN"})["warnings"])

    def test_news_sentiment_flags_negative_security_event(self):
        result=score_news([{"title":"Major crypto exchange suffers hack exploit","description":"Bitcoin markets react","link":"https://example.com/a","source":"test"}])
        self.assertEqual(result["sentiment"],"NEGATIVE")

    def test_market_brief_formats_without_news(self):
        brief={"overall":"MIXED / SIDEWAYS","assets":[{"symbol":"BTC/USDT:USDT","trend":"MIXED","change_24h_pct":0.2}],
               "news":{"sentiment":"MIXED / UNCLEAR","score":0,"headlines":[]}}
        self.assertIn("MARKET + NEWS BRIEF",format_market_brief(brief))\n\n    def test_listing_age_filter(self):\n        now=2_000_000_000\n        self.assertTrue(is_recent_listing({"published_timestamp":now-3600},14,now))\n        self.assertFalse(is_recent_listing({"published_timestamp":now-20*86400},14,now))

    def test_event_feed_contains_sources(self):
        for event in load_verified_events():
            self.assertTrue(event["source_url"].startswith("https://"))
            self.assertTrue(event.get("event_date_utc"))

if __name__=="__main__": unittest.main()
