"""Central safe defaults."""
import os
MODE=os.getenv("ASTRA_MODE","SIGNALS").upper()
EXCHANGE="WEEX"; QUOTE=os.getenv("ASTRA_QUOTE","USDT")
MAX_SYMBOLS=int(os.getenv("ASTRA_MAX_SYMBOLS","200"))
MIN_QUOTE_VOLUME=float(os.getenv("ASTRA_MIN_QUOTE_VOLUME","100000"))
TIMEFRAMES=("5m","15m","1h","4h"); CANDLE_LIMIT=260
MIN_RISK_REWARD=float(os.getenv("ASTRA_MIN_RISK_REWARD","1.5"))
SIGNAL_TTL_HOURS=float(os.getenv("ASTRA_SIGNAL_TTL_HOURS","24"))
LIVE_ORDERS_ENABLED=False
