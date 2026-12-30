"""Public Binance Alpha discovery and source-verified event-watchlist helpers."""
import json, os, urllib.request
BASE="https://www.binance.com"
TOKEN_LIST="/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"
EVENTS_FILE=os.getenv("ASTRA_EVENTS_FILE","data/event_watchlist.json")

def get_json(url,timeout=20):
    req=urllib.request.Request(url,headers={"User-Agent":"Astra-Trader-AI/1.0"})
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def fetch_alpha_tokens():
    payload=get_json(BASE+TOKEN_LIST)
    if not isinstance(payload,dict) or payload.get("success") is False:
        raise RuntimeError("Binance Alpha token-list response unsuccessful")
    data=payload.get("data") or []
    if not isinstance(data,list): raise RuntimeError("Unexpected Alpha response")
    return data

def number(item,key):
    try:
        value=float(item.get(key))
        return value if value==value and abs(value)!=float("inf") else None
    except (TypeError,ValueError): return None

def score_alpha_token(token):
    change=number(token,"percentChange24h"); volume=number(token,"volume24h")
    liquidity=number(token,"liquidity"); market_cap=number(token,"marketCap")
    score=0; flags=[]; warnings=[]
    if change is None: warnings.append("24h change unavailable")
    elif 3<=change<=18: score+=2; flags.append("moderate positive momentum")
    elif change>18: score+=1; warnings.append("already extended: avoid chasing")
    elif change<=-12: warnings.append("sharp 24h decline: downside risk")
    if volume is None: warnings.append("volume unavailable")
    elif volume>=100000: score+=2; flags.append("reported volume above threshold")
    if liquidity is None: warnings.append("liquidity unavailable")
    elif liquidity>=250000: score+=2; flags.append("reported liquidity relatively stronger")
    elif liquidity<50000: warnings.append("thin reported liquidity")
    if volume is not None and liquidity and liquidity>0 and volume/liquidity>8:
        warnings.append("unusually high volume/liquidity: verify manipulation risk")
    if market_cap and liquidity and liquidity/market_cap<0.01:
        warnings.append("liquidity small relative to reported market cap")
    if change is not None and change>35: warnings.append("pump-chase risk: wait for consolidation")
    status="HIGH_RISK_WATCH" if len(warnings)>=2 else ("ALPHA_WATCH" if score>=5 else "MONITOR")
    # Screening verdict only; this is not a guaranteed buy call.
    buy_candidate = (score >= 5 and change is not None and 0 <= change <= 18
                     and volume is not None and volume >= 100000
                     and liquidity is not None and liquidity >= 250000
                     and len(warnings) == 0)
    verdict = "RESEARCH_BUY_CANDIDATE" if buy_candidate else "DO_NOT_BUY_NOW"
    return {"status":status,"verdict":verdict,"score":score,"flags":flags,"warnings":warnings}

def scan_alpha(limit=100):
    rows=[]
    for token in fetch_alpha_tokens()[:max(1,int(limit))]:
        rows.append({"symbol":token.get("symbol"),"name":token.get("name"),"token_id":token.get("tokenId"),
            "chain":token.get("chainName"),"contract":token.get("contractAddress"),
            "price":number(token,"price"),"change_24h_pct":number(token,"percentChange24h"),
            "volume_24h":number(token,"volume24h"),"liquidity":number(token,"liquidity"),
            "market_cap":number(token,"marketCap"),**score_alpha_token(token)})
    return sorted(rows,key=lambda x:(x["score"],x.get("volume_24h") or 0),reverse=True)

def load_verified_events():
    try:
        with open(EVENTS_FILE,encoding="utf-8") as f: data=json.load(f)
    except (OSError,json.JSONDecodeError): return []
    if not isinstance(data,list): return []
    return [e for e in data if isinstance(e,dict) and all(e.get(k) for k in
        ("project","event_type","event_date_utc","source_url")) and str(e["source_url"]).startswith("https://")]
