"""Telegram notifications; bot credentials are read only from environment."""
import html
import json
import os
import urllib.parse
import urllib.request

def send_text(text):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not chat:
        print("Telegram not configured: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets.")
        return False
    data=urllib.parse.urlencode({"chat_id":chat,"text":text,"parse_mode":"HTML","disable_web_page_preview":"true"}).encode()
    req=urllib.request.Request("https://api.telegram.org/bot{}/sendMessage".format(token),data=data,method="POST")
    try:
        with urllib.request.urlopen(req,timeout=20) as response: result=json.loads(response.read().decode())
        if not result.get("ok"):
            print("Telegram rejected message: {}".format(result.get("description","unknown"))); return False
        print("Telegram alert delivered."); return True
    except Exception as error:
        print("Telegram delivery failed: {}: {}".format(type(error).__name__,error)); return False

def send_signal(s):
    side="LONG 🟢" if s.get("side")=="BUY" else "SHORT 🔴"
    lines=["<b>ASTRA — CONFIRMED TRADE SETUP</b>","<b>{}</b> | {}".format(html.escape(str(s.get("symbol","?"))),side),
      "Entry ({}): <code>{:.10g}</code>".format(s.get("entry_timeframe","?"),float(s["entry"])),
      "SL: <code>{:.10g}</code>".format(float(s["stop_loss"]))]
    for i in range(1,5):
        if s.get("tp{}".format(i)) is not None: lines.append("TP{}: <code>{:.10g}</code>".format(i,float(s["tp{}".format(i)])))
    lines.append("TP1 R:R: <b>1:{:.2f}</b>".format(float(s.get("risk_reward_tp1",0))))
    lines.append("Votes BUY/SELL: {}/{}".format(s.get("votes",{}).get("buy",0),s.get("votes",{}).get("sell",0)))
    for label,key in (("Reasons","reasons"),("Warnings","warnings")):
        values=s.get(key) or []
        if values: lines.append("<b>{}</b>\n{}".format(label,"\n".join("• "+html.escape(str(x)) for x in values[:4])))
    lines.append("<i>Manual review only. No orders placed. Verify liquidity, spread and news.</i>")
    return send_text("\n".join(lines))

def send_signal_update(event):
    """Send one milestone/terminal update for a previously issued signal."""
    kind = str(event.get("kind", "UPDATE"))
    symbol = html.escape(str(event.get("symbol", "?")))
    side = "LONG 🟢" if event.get("side") == "BUY" else "SHORT 🔴"
    if kind.startswith("TP"):
        heading = "🎯 ASTRA — {} HIT".format(html.escape(kind))
        lines = [heading, "<b>{}</b> | {}".format(symbol, side),
                 "Target: <code>{:.10g}</code>".format(float(event.get("target", 0))),
                 "Entry: <code>{:.10g}</code>".format(float(event.get("entry", 0))),
                 "Reached targets: {}".format(", ".join("TP{}".format(x) for x in event.get("reached_targets", []))),
                 "Signal remains under monitoring for the next target / SL."]
    elif kind == "STOPPED":
        lines = ["<b>⚠️ ASTRA — STOP LOSS HIT</b>", "<b>{}</b> | {}".format(symbol, side),
                 "SL: <code>{:.10g}</code>".format(float(event.get("price", event.get("stop_loss", 0)))),
                 "Targets reached before SL: {}".format(", ".join("TP{}".format(x) for x in event.get("targets_already_hit", [])) or "None"),
                 "Signal monitoring closed."]
    elif kind == "EXPIRED":
        lines = ["<b>⌛ ASTRA — SIGNAL EXPIRED</b>", "<b>{}</b> | {}".format(symbol, side),
                 "Validity window elapsed; no further monitoring for this signal."]
    else:
        lines = ["<b>⚠️ ASTRA — AMBIGUOUS RESULT</b>", "<b>{}</b> | {}".format(symbol, side),
                 html.escape(str(event.get("note", "SL and TP were both touched in one candle; sequence is unknown."))),
                 "Not counted as a win or loss."]
    return send_text("\n".join(lines))

def send_alpha_alert(item):
    status=item.get("status")
    title="BINANCE ALPHA — {}".format(status)
    lines=["<b>{}</b>".format(title),"<b>{}</b> ({})".format(html.escape(str(item.get("name") or item.get("symbol") or "?")),html.escape(str(item.get("symbol") or "?"))),
      "Decision: <b>{}</b>".format("BUY CANDIDATE — REVIEW" if item.get("verdict")=="RESEARCH_BUY_CANDIDATE" else "DO NOT BUY NOW"),"24h change: {}%".format(item.get("change_24h_pct")),"24h volume: {}".format(item.get("volume_24h")),
      "Liquidity: {}".format(item.get("liquidity")),"Screen score: {}".format(item.get("score"))]
    warnings=item.get("warnings") or []
    if warnings: lines.append("<b>Risk flags</b>\n"+"\n".join("• "+html.escape(str(x)) for x in warnings[:5]))
    lines.append("<i>Rule-based screening only, not financial advice or a guaranteed entry. Verify contract, chart, liquidity and unlock risk.</i>")
    return send_text("\n".join(lines))

def send_market_alert(item):
    status = str(item.get("status", "MARKET WATCH"))
    emoji = "🚀" if "PUMP" in status else "⚠️"
    lines = [
        "<b>ASTRA — {} {}</b>".format(emoji, html.escape(status)),
        "<b>{}</b>".format(html.escape(str(item.get("symbol", "?")))),
        "Price: <code>{:.10g}</code>".format(float(item.get("price", 0))),
        "15m move: <b>{:+.2f}%</b>".format(float(item.get("change_15m_pct", 0))),
        "1h move: <b>{:+.2f}%</b>".format(float(item.get("change_1h_pct", 0))),
        "Volume vs 20-candle average: <b>{:.2f}x</b>".format(float(item.get("volume_ratio", 0))),
        "Breakout/breakdown: {}".format("Yes" if item.get("breakout") else "No"),
        "Detection score: {}/7".format(int(item.get("score", 0)))
    ]
    for warning in item.get("warnings") or []:
        lines.append("<i>{}</i>".format(html.escape(str(warning))))
    return send_text("\n".join(lines))

def send_market_brief(brief):
    from news_scanner import format_market_brief
    return send_text(format_market_brief(brief))

def send_listing_alert(item):
    lines = [
        "<b>ASTRA — OFFICIAL BINANCE LISTING</b>",
        "<b>{}</b>".format(html.escape(str(item.get("status", "LISTING ANNOUNCEMENT")))),
        html.escape(str(item.get("title", "New listing notice"))),
        "Published (UTC): {}".format(html.escape(str(item.get("published_at_utc") or "time unavailable"))),
        '<a href="{}">Official Binance announcement</a>'.format(html.escape(str(item.get("url", "")), quote=True)),
        "<i>Official announcement watch only. Listing news can trigger volatility; verify the exact asset, market and liquidity before acting.</i>"
    ]
    return send_text("\n".join(lines))
