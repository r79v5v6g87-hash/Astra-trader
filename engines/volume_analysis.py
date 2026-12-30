"""Relative volume analysis."""
import pandas as pd
def analyze(candles):
 d=candles if isinstance(candles,pd.DataFrame) else pd.DataFrame(candles,columns=["timestamp","open","high","low","close","volume"])
 if len(d)<21:return {"ratio":None,"status":"INSUFFICIENT_DATA"}
 base=float(d["volume"].iloc[-21:-1].mean()); ratio=float(d["volume"].iloc[-1])/base if base>0 else None
 return {"ratio":round(ratio,2) if ratio is not None else None,"status":"UNUSUAL_VOLUME" if ratio is not None and ratio>=1.8 else "NORMAL"}
