"""SMC evidence facade."""
from strategies import analyze_market
def analyze(candles):
 r=analyze_market(candles); return {"signal":r.get("signal","WAIT"),"score":r.get("score",0),"reasons":r.get("reasons",[]),"warnings":r.get("warnings",[])}
