"""Free deterministic analyst; no paid AI API."""
def summarize(signal,market_context=None):
 s=signal or {}; c=market_context or {}
 return {"verdict":"SETUP_DETECTED" if s.get("side") in ("BUY","SELL") else "NO_TRADE","direction":s.get("side","WAIT"),"score":s.get("score",0),"market_context":c.get("overall","NOT_AVAILABLE"),"explanation":"Rule-based synthesis of price action, SMC and timeframe evidence; verify liquidity and risk manually."}
