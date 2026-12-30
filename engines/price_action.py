"""Price-action facade."""
from strategies import analyze_market
def analyze(candles): return analyze_market(candles)
