import unittest
from intelligence_scanner import score_alpha_token,load_verified_events

class SafetyTests(unittest.TestCase):
    def test_extended_token_is_not_promoted_as_entry(self):
        result=score_alpha_token({"percentChange24h":"42","volume24h":"2000000","liquidity":"300000"})
        self.assertIn("avoid chasing"," ".join(result["warnings"]))
    def test_missing_data_is_flagged(self):
        self.assertTrue(score_alpha_token({"symbol":"UNKNOWN"})["warnings"])
    def test_event_feed_contains_sources(self):
        for event in load_verified_events():
            self.assertTrue(event["source_url"].startswith("https://"))
            self.assertTrue(event.get("event_date_utc"))

if __name__=="__main__": unittest.main()
