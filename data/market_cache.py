"""Small process-local cache-key helper."""
from functools import lru_cache
@lru_cache(maxsize=512)
def cache_key(symbol,timeframe,candle_timestamp): return "{}:{}:{}".format(symbol,timeframe,candle_timestamp)
def clear_cache(): cache_key.cache_clear()
