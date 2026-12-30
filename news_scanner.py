"""Free RSS headline sentiment and BTC/ETH market-regime context."""
import email.utils
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

FEEDS = (
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("CryptoSlate", "https://cryptoslate.com/feed/"),
)
POS = ("etf approval", "adoption", "institutional", "bullish", "inflow", "rate cut", "partnership", "approval")
NEG = ("hack", "exploit", "breach", "lawsuit", "sec sues", "ban ", "liquidation", "insolvency", "bankruptcy", "outflow", "rate hike", "fraud", "rug pull", "depeg")
RELEVANT = ("bitcoin", "ethereum", "crypto", "sec", "federal reserve", "fed ", "etf", "hack", "exploit", "liquidation", "cpi", "inflation", "interest rate", "stablecoin", "binance")


def fetch_headlines():
    found = []
    for source, url in FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AstraMarketBrief/1.0"})
            with urllib.request.urlopen(req, timeout=12) as response:
                root = ET.fromstring(response.read())
            for node in root.findall(".//item")[:15]:
                title = (node.findtext("title") or "").strip()
                link = (node.findtext("link") or "").strip()
                desc = (node.findtext("description") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                if not title or not link.startswith("https://"):
                    continue
                try:
                    dt = email.utils.parsedate_to_datetime(pub)
                    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
                    age = (datetime.now(timezone.utc)-dt.astimezone(timezone.utc)).total_seconds()/3600
                    if age < -2 or age > 72: continue
                except Exception:
                    age = None
                found.append({"source":source,"title":title[:240],"link":link,"description":desc[:400],"age_hours":age})
        except Exception as exc:
            print("News feed unavailable {}: {}".format(source, exc))
    unique, seen = [], set()
    for item in found:
        key = item["link"].split("?")[0].lower()
        if key not in seen:
            seen.add(key); unique.append(item)
    return unique


def score_news(items):
    positive = negative = 0
    headlines = []
    for item in items:
        content = (" "+item["title"].lower()+" "+item["description"].lower()+" ")
        if not any(word in content for word in RELEVANT): continue
        p = sum(word in content for word in POS)
        n = sum(word in content for word in NEG)
        positive += min(p, 2); negative += min(n, 2)
        if p or n or any(x in content for x in ("sec","federal reserve","hack","exploit","etf")):
            headlines.append({**item,"tone":"POSITIVE" if p>n else "NEGATIVE" if n>p else "MIXED"})
    score = positive-negative
    tone = "POSITIVE" if score>=2 else "NEGATIVE" if score<=-2 else "MIXED / UNCLEAR"
    return {"sentiment":tone,"score":score,"headlines":headlines[:8],"feed_items":len(items)}


def _pair(exchange, symbol):
    candles = exchange.fetch_ohlcv(symbol, timeframe="4h", limit=80)
    closes = [float(row[4]) for row in (candles or [])[:-1] if row[4] is not None]
    if len(closes)<51 or closes[-1]<=0: raise ValueError("insufficient closed 4h candles")
    import pandas as pd
    s = pd.Series(closes)
    e20=float(s.ewm(span=20,adjust=False).mean().iloc[-1])
    e50=float(s.ewm(span=50,adjust=False).mean().iloc[-1])
    trend="BULLISH" if closes[-1]>e50 and e20>e50 else "BEARISH" if closes[-1]<e50 and e20<e50 else "MIXED"
    return {"symbol":symbol,"trend":trend,"change_24h_pct":round((closes[-1]/closes[-7]-1)*100,2)}


def market_brief(exchange):
    assets=[]; errors=[]
    for symbol in ("BTC/USDT:USDT","ETH/USDT:USDT"):
        try: assets.append(_pair(exchange,symbol))
        except Exception as exc: errors.append("{}: {}".format(symbol,exc))
    if len(assets)==2 and all(x["trend"]=="BULLISH" for x in assets): regime="RISK-ON / BULLISH"
    elif len(assets)==2 and all(x["trend"]=="BEARISH" for x in assets): regime="RISK-OFF / BEARISH"
    else: regime="MIXED / SIDEWAYS"
    news=score_news(fetch_headlines())
    overall=regime
    if regime.startswith("RISK-ON") and news["sentiment"]=="NEGATIVE": overall="CAUTION — bullish structure, negative news"
    elif regime.startswith("RISK-OFF") and news["sentiment"]=="POSITIVE": overall="BEARISH STRUCTURE — positive news, wait for confirmation"
    return {"regime":regime,"overall":overall,"assets":assets,"news":news,"errors":errors}


def format_market_brief(brief):
    import html
    lines=["<b>ASTRA — MARKET + NEWS BRIEF</b>","<b>Market condition:</b> "+html.escape(brief["overall"]),"<b>BTC/ETH 4H structure</b>"]
    for a in brief["assets"]:
        lines.append("{}: {} | 24h {:+.2f}%".format(a["symbol"].split("/")[0],a["trend"],a["change_24h_pct"]))
    n=brief["news"]
    lines.append("<b>News sentiment:</b> {} (score {:+d}; {} relevant headlines)".format(n["sentiment"],n["score"],len(n["headlines"])))
    for item in n["headlines"][:4]:
        title=html.escape(item["title"])
        lines.append('• <a href="{}">{}</a> — {} ({})'.format(html.escape(item["link"], quote=True),title,item["source"],item["tone"]))
    if not n["headlines"]: lines.append("No clear high-impact headline found in recent feeds.")
    if brief.get("errors"): lines.append("<i>Partial market data: {}</i>".format(html.escape("; ".join(brief["errors"]))))
    lines.append("<i>Context only, not a prediction. Check funding, liquidity and risk.</i>")
    return "\n".join(lines)
