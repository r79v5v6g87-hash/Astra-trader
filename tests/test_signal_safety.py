import unittest
from intelligence_scanner import score_alpha_token,load_verified_events
from news_scanner import score_news,format_market_brief
from listing_scanner import is_recent_listing
from signal_bot import entry_quality_ok, timeframe_alignment_ok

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
        self.assertIn("MARKET + NEWS BRIEF",format_market_brief(brief))

    def test_listing_age_filter(self):
        now=2_000_000_000
        self.assertTrue(is_recent_listing({"published_timestamp":now-3600},14,now))
        self.assertFalse(is_recent_listing({"published_timestamp":now-20*86400},14,now))


    def test_entry_quality_requires_independent_confirmation(self):
        base = {
            "5m": {"signal": "WAIT", "score": 0},
            "15m": {"signal": "BUY", "score": 8, "warnings": [],
                    "reasons": ["break of structure", "engulfing price action"]},
            "1h": {"signal": "BUY", "score": 2},
            "4h": {"signal": "WAIT", "score": 0},
        }
        # A higher-timeframe vote cannot replace the required 5m trigger.
        self.assertFalse(entry_quality_ok("BUY", base))
        base["5m"] = {"signal": "BUY", "score": 3}
        self.assertTrue(entry_quality_ok("BUY", base))

    def test_higher_timeframe_trend_context_can_confirm_without_fresh_signal(self):
        analyses = {
            "5m": {"signal": "BUY", "score": 3},
            "15m": {"signal": "BUY", "score": 8, "warnings": [],
                    "reasons": ["break of structure", "engulfing price action"]},
            "1h": {"signal": "WAIT", "trend": "BULLISH", "market_structure": "NO_CONFIRMED_BREAK"},
            "4h": {"signal": "WAIT", "trend": "BEARISH", "market_structure": "NO_CONFIRMED_BREAK"},
        }
        self.assertTrue(timeframe_alignment_ok("BUY", "BUY", "BUY", analyses["1h"], analyses["4h"]))
        self.assertTrue(entry_quality_ok("BUY", analyses))

    def test_neutral_higher_timeframes_without_confirmation_block_setup(self):
        analyses = {
            "5m": {"signal": "BUY", "score": 3},
            "15m": {"signal": "BUY", "score": 8, "warnings": [],
                    "reasons": ["break of structure", "engulfing price action"]},
            "1h": {"signal": "WAIT", "score": 0},
            "4h": {"signal": "WAIT", "score": 0},
        }
        self.assertFalse(entry_quality_ok("BUY", analyses))

    def test_single_opposing_higher_timeframe_blocks_setup(self):
        analyses = {
            "5m": {"signal": "BUY", "score": 4},
            "15m": {"signal": "BUY", "score": 8, "warnings": [],
                    "reasons": ["break of structure", "engulfing price action"]},
            "1h": {"signal": "SELL", "score": 4},
            "4h": {"signal": "WAIT", "score": 0},
        }
        self.assertFalse(entry_quality_ok("BUY", analyses))

    def test_both_opposing_higher_timeframes_block_setup(self):
        analyses = {
            "5m": {"signal": "BUY", "score": 3},
            "15m": {"signal": "BUY", "score": 8, "warnings": [],
                    "reasons": ["change of character", "liquidity sweep", "engulfing price action"]},
            "1h": {"signal": "SELL", "score": 4},
            "4h": {"signal": "SELL", "score": 5},
        }
        self.assertFalse(entry_quality_ok("BUY", analyses))
        analyses["1h"]["signal"] = "BUY"
        analyses["4h"]["signal"] = "WAIT"
        self.assertTrue(entry_quality_ok("BUY", analyses))

    def test_entry_quality_rejects_opposite_fast_trigger(self):
        analyses = {
            "5m": {"signal": "SELL", "score": 5},
            "15m": {"signal": "BUY", "score": 8, "warnings": []},
            "1h": {"signal": "BUY", "score": 5},
            "4h": {"signal": "WAIT", "score": 0},
        }
        self.assertFalse(entry_quality_ok("BUY", analyses))

    def test_entry_quality_rejects_stretched_15m_momentum(self):
        analyses = {
            "5m": {"signal": "BUY", "score": 5},
            "15m": {"signal": "BUY", "score": 5, "warnings": ["RSI is overbought; avoid chasing"],
                    "reasons": ["break of structure", "engulfing price action"]},
            "1h": {"signal": "WAIT", "score": 0},
            "4h": {"signal": "WAIT", "score": 0},
        }
        self.assertFalse(entry_quality_ok("BUY", analyses))

    def test_event_feed_contains_sources(self):
        for event in load_verified_events():
            self.assertTrue(event["source_url"].startswith("https://"))
            self.assertTrue(event.get("event_date_utc"))

if __name__=="__main__": unittest.main()
