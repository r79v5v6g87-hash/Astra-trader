"""Recent swing liquidity sweep proxy."""
import pandas as pd
def analyze(candles,lookback=20):
 d=candles if isinstance(candles,pd.DataFrame) else pd.DataFrame(candles,columns=["timestamp","open","high","low","close","volume"])
 if len(d)<lookback+2:return {"sweep":"UNKNOWN"}
 p=d.iloc[-lookback-1:-1]; x=d.iloc[-1]
 lo=float(p["low"].min()); hi=float(p["high"].max())
 return {"sweep":"SELL_SIDE" if float(x["low"])<lo and float(x["close"])>lo else "BUY_SIDE" if float(x["high"])>hi and float(x["close"])<hi else "NONE"}
