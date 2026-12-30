"""Signal-only journal; no exchange orders are submitted."""
import json, os
from datetime import datetime, timezone

JOURNAL_PATH=os.getenv("ASTRA_JOURNAL_PATH","data/signals.jsonl")
STATE_PATH=os.getenv("ASTRA_STATE_PATH","data/signal_state.json")

def now():
    return datetime.now(timezone.utc).isoformat()

def read_state():
    try:
        with open(STATE_PATH,encoding="utf-8") as f: return json.load(f)
    except (OSError,json.JSONDecodeError):
        return {"active":{},"closed":[]}

def write_state(state):
    os.makedirs(os.path.dirname(STATE_PATH) or ".",exist_ok=True)
    tmp=STATE_PATH+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(state,f,ensure_ascii=False,indent=2)
    os.replace(tmp,STATE_PATH)

def record_signal(signal):
    if signal.get("side") not in ("BUY","SELL"): return False
    if any(signal.get(k) is None for k in ("symbol","entry","stop_loss","tp1","signal_candle")): return False
    state=read_state()
    key="{}:{}:{}".format(signal["symbol"],signal["side"],signal["signal_candle"])
    if key in state["active"] or any(x.get("id")==key for x in state["closed"]): return False
    item=dict(signal); item.update({"id":key,"status":"ACTIVE","created_at":now()})
    state["active"][key]=item; write_state(state)
    os.makedirs(os.path.dirname(JOURNAL_PATH) or ".",exist_ok=True)
    with open(JOURNAL_PATH,"a",encoding="utf-8") as f: f.write(json.dumps(item,ensure_ascii=False)+"\n")
    return True

def update_outcomes(symbol,candles):
    if not candles: return
    state=read_state(); changed=False
    for key,item in list(state["active"].items()):
        if item.get("symbol")!=symbol: continue
        side=item["side"]; stop=float(item["stop_loss"])
        targets=[float(item["tp{}".format(i)]) for i in range(1,5) if item.get("tp{}".format(i)) is not None]
        for candle in candles:
            ts,op,high,low,close,vol=candle[:6]
            if int(ts)<=int(item.get("signal_candle_ms",0)): continue
            stop_hit=(float(low)<=stop) if side=="BUY" else (float(high)>=stop)
            hits=[i+1 for i,t in enumerate(targets) if (float(high)>=t if side=="BUY" else float(low)<=t)]
            if stop_hit:
                item.update({"status":"STOPPED","exit_price":stop,"closed_at":now(),"outcome":"STOP_FIRST"})
            elif hits:
                level=min(hits); item.update({"status":"TP{}".format(level),"exit_price":targets[level-1],"closed_at":now(),"outcome":"TARGET_HIT"})
            else: continue
            state["closed"].append(item); del state["active"][key]; changed=True; break
    if changed: write_state(state)

def summary():
    state=read_state(); closed=state["closed"]
    wins=sum(1 for x in closed if x.get("outcome")=="TARGET_HIT")
    stopped=sum(1 for x in closed if x.get("status")=="STOPPED")
    return {"active":len(state["active"]),"closed":len(closed),"targets_hit":wins,"stopped":stopped,
            "target_rate_pct":round(100*wins/len(closed),1) if closed else 0.0}
