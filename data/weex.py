"""WEEX public market-data adapter; no order methods."""
import ccxt
from config import QUOTE,MAX_SYMBOLS,MIN_QUOTE_VOLUME
def client(): return ccxt.weex({"enableRateLimit":True,"timeout":25000,"options":{"defaultType":"swap"}})
def perpetual_universe(exchange=None):
 exchange=exchange or client(); markets=exchange.load_markets(); tickers=exchange.fetch_tickers(); rows=[]
 for symbol,m in markets.items():
  if not(m.get("active") and m.get("swap") and m.get("linear") and m.get("settle")==QUOTE): continue
  try: volume=float((tickers.get(symbol) or {}).get("quoteVolume") or 0)
  except (TypeError,ValueError): volume=0
  if volume>=MIN_QUOTE_VOLUME: rows.append((symbol,volume))
 rows.sort(key=lambda x:x[1],reverse=True); return [s for s,_ in rows[:MAX_SYMBOLS]]
def closed_ohlcv(exchange,symbol,timeframe,limit=260): return (exchange.fetch_ohlcv(symbol,timeframe=timeframe,limit=limit) or [])[:-1]
