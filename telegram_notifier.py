"""Telegram delivery for newly confirmed Astra signals; secrets are read from env."""
import html
import json
import os
import urllib.parse
import urllib.request

def send_signal(signal):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat_id=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not chat_id:
        print("Telegram not configured: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID repository secrets.")
        return False
    def price(value):
        return "—" if value is None else format(float(value),".10g")
    side="LONG 🟢" if signal.get("side")=="BUY" else "SHORT 🔴"
    lines=[
        "<b>ASTRA — CONFIRMED SIGNAL</b>",
        "<b>{}</b> | {}".format(html.escape(str(signal.get("symbol","?"))),side),
        "Entry timeframe: <b>{}</b>".format(html.escape(str(signal.get("entry_timeframe","?")))),
        "Entry: <code>{}</code>".format(price(signal.get("entry"))),
        "Stop Loss: <code>{}</code>".format(price(signal.get("stop_loss"))),
    ]
    for n in range(1,5):
        val=signal.get("tp{}".format(n))
        if val is not None: lines.append("TP{}: <code>{}</code>".format(n,price(val)))
    lines.extend([
        "TP1 R:R: <b>1:{:.2f}</b>".format(float(signal.get("risk_reward_tp1",0))),
        "Timeframe votes: BUY {} / SELL {}".format(signal.get("votes",{}).get("buy",0),signal.get("votes",{}).get("sell",0)),
        "Confirmation: <b>{}</b>".format(html.escape(str(signal.get("confidence_label","CONFIRMED")))),
    ])
    reasons=signal.get("reasons") or []
    if reasons: lines.append("<b>Reasons</b>\n"+ "\n".join("• "+html.escape(str(x)) for x in reasons[:5]))
    warnings=signal.get("warnings") or []
    if warnings: lines.append("<b>Warnings</b>\n"+ "\n".join("• "+html.escape(str(x)) for x in warnings[:4]))
    lines.extend(["\n<i>Manual review only. Not financial advice. No orders placed.</i>","<i>Confirm spread, liquidity, funding and news before any trade.</i>"])
    body=urllib.parse.urlencode({"chat_id":chat_id,"text":"\n".join(lines),"parse_mode":"HTML","disable_web_page_preview":"true"}).encode()
    req=urllib.request.Request("https://api.telegram.org/bot{}/sendMessage".format(token),data=body,method="POST")
    try:
        with urllib.request.urlopen(req,timeout=20) as response:
            result=json.loads(response.read().decode())
        if not result.get("ok"):
            print("Telegram API rejected message: {}".format(result.get("description","unknown error")))
            return False
        print("Telegram signal delivered.")
        return True
    except Exception as error:
        print("Telegram delivery failed: {}: {}".format(type(error).__name__,error))
        return False
