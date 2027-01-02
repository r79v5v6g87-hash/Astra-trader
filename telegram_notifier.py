"""Telegram notifications with bounded retries for transient network/API failures."""
import html
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


def send_text(text):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not chat:
        print("Telegram not configured: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets.")
        return False
    data=urllib.parse.urlencode({"chat_id":chat,"text":text,"parse_mode":"HTML","disable_web_page_preview":"true"}).encode()
    url="https://api.telegram.org/bot{}/sendMessage".format(token)
    # GitHub-hosted runners occasionally see transient connection resets. Retry
    # network errors, rate limits and Telegram 5xx responses without duplicating
    # a message after a confirmed successful response.
    for attempt in range(3):
        req=urllib.request.Request(url,data=data,method="POST",
            headers={"User-Agent":"AstraTraderTelegram/1.1"})
        try:
            with urllib.request.urlopen(req,timeout=25) as response:
                result=json.loads(response.read().decode())
            if result.get("ok"):
                print("Telegram alert delivered.")
                return True
            description=result.get("description","unknown")
            error_code=int(result.get("error_code") or 0)
            print("Telegram rejected message ({}): {}".format(error_code,description))
            if error_code != 429 and error_code < 500:
                return False
            retry_after=(result.get("parameters") or {}).get("retry_after", 2)
        except urllib.error.HTTPError as error:
            body=""
            try: body=error.read().decode("utf-8","replace")
            except Exception: pass
            print("Telegram HTTP error {}: {}".format(error.code,body[:300]))
            if error.code != 429 and error.code < 500:
                return False
            retry_after=2
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as error:
            print("Telegram delivery attempt {}/3 failed: {}: {}".format(
                attempt+1,type(error).__name__,error))
            retry_after=2
        if attempt < 2:
            try: time.sleep(min(8,max(1,int(retry_after))))
            except (TypeError,ValueError): time.sleep(2)
    print("Telegram delivery failed after 3 attempts; event remains eligible for retry.")
    return False




def _safe(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return format(value, ".10g")
    return html.escape(str(value))


def send_signal(signal):
    side = signal.get("side", "UNKNOWN")
    title = "🟢 LONG" if side in ("BUY", "LONG") else "🔴 SHORT"
    lines = [
        "<b>ASTRA — FUTURES SIGNAL</b>",
        "{} | <b>{}</b>".format(_safe(signal.get("symbol")), title),
        "Entry TF: {}".format(_safe(signal.get("entry_timeframe"))),
        "Entry: <code>{}</code>".format(_safe(signal.get("entry"))),
        "Stop Loss: <code>{}</code>".format(_safe(signal.get("stop_loss"))),
    ]
    for n in range(1, 5):
        value = signal.get("tp{}".format(n))
        if value is not None:
            lines.append("TP{}: <code>{}</code>".format(n, _safe(value)))
    lines += [
        "R:R (TP1): 1:{}".format(_safe(signal.get("risk_reward_tp1"))),
        "Score: {}".format(_safe(signal.get("score"))),
        "Analysis: Price Action + SMC + higher-timeframe confirmation",
        "TP method: recent confirmed swing/liquidity levels (R:R is informational)",
    ]
    reasons = signal.get("reasons") or []
    if reasons:
        lines.append("<b>Reasons</b>")
        lines.extend("• {}".format(_safe(reason)) for reason in reasons[:6])
    warnings = signal.get("warnings") or []
    if warnings:
        lines.append("<b>Warnings</b>")
        lines.extend("⚠️ {}".format(_safe(warning)) for warning in warnings[:4])
    lines.append("<i>Manual review only — no orders placed.</i>")
    return send_text("\n".join(lines))


def send_signal_update(event):
    kind = event.get("kind", "UPDATE")
    labels = {
        "TP1": "🎯 TP1 reached", "TP2": "🎯 TP2 reached",
        "TP3": "🎯 TP3 reached", "TP4": "🎯 TP4 reached",
        "STOPPED": "🛑 Stop Loss reached", "EXPIRED": "⌛ Signal expired",
        "AMBIGUOUS": "⚠️ Outcome ambiguous",
    }
    lines = [
        "<b>ASTRA — SIGNAL UPDATE</b>",
        "{}".format(labels.get(kind, _safe(kind))),
        "Market: {}".format(_safe(event.get("symbol"))),
        "Side: {}".format(_safe(event.get("side"))),
    ]
    price = event.get("target", event.get("price"))
    if price is not None:
        lines.append("Price: <code>{}</code>".format(_safe(price)))
    if event.get("reached_targets"):
        lines.append("Targets reached: {}".format(_safe(", ".join("TP{}".format(x) for x in event["reached_targets"]))))
    if event.get("note"):
        lines.append(_safe(event["note"]))
    return send_text("\n".join(lines))


def send_alpha_alert(item):
    lines = [
        "<b>ASTRA — BINANCE ALPHA WATCH</b>",
        "Token: {}".format(_safe(item.get("symbol"))),
        "Name: {}".format(_safe(item.get("name"))),
        "Status: {}".format(_safe(item.get("status"))),
        "Verdict: {}".format(_safe(item.get("verdict"))),
        "Current price: <code>{}</code>".format(_safe(item.get("price"))),
        "Score: {}/10".format(_safe(item.get("score"))),
        "24h change: {}%".format(_safe(item.get("change_24h_pct"))),
        "Volume: {}".format(_safe(item.get("volume_24h"))),
        "Liquidity: {}".format(_safe(item.get("liquidity"))),
    ]
    if item.get("warnings"):
        lines.append("Warnings: {}".format(_safe("; ".join(item["warnings"][:4]))))
    lines.append("<i>Watchlist screening, not a trade entry.</i>")
    return send_text("\n".join(lines))


def send_alpha_outcome(event):
    verdicts = {
        "SUCCESS": "✅ موفق — قیمت حداقل ۲۰٪ بالا رفت",
        "WRONG_DIRECTION": "❌ ناموفق — قیمت حداقل ۵٪ پایین رفت",
        "NO_CLEAR_MOVE": "➖ افزایش ۲۰٪ ثبت نشد",
    }
    lines = [
        "<b>ASTRA — BINANCE ALPHA RESULT</b>",
        "Token: {}".format(_safe(event.get("symbol"))),
        "Name: {}".format(_safe(event.get("name"))),
        "Review after: {}".format(_safe(event.get("horizon"))),
        "Result: <b>{}</b>".format(verdicts.get(event.get("verdict"), _safe(event.get("verdict")))),
        "Alert price: <code>{}</code>".format(_safe(event.get("alert_price"))),
        "Checked price: <code>{}</code>".format(_safe(event.get("final_price"))),
        "Change since alert: <b>{}%</b>".format(_safe(event.get("change_pct"))),
        "<i>Measured from the alert price; watchlist result, not a trade recommendation.</i>",
    ]
    return send_text("\n".join(lines))

def send_market_alert(item):
    lines = [
        "<b>ASTRA — PUMP / DUMP WATCH</b>",
        "Market: {}".format(_safe(item.get("symbol"))),
        "Status: {}".format(_safe(item.get("status"))),
        "Direction: {}".format(_safe(item.get("direction"))),
        "Price at alert: <code>{}</code>".format(_safe(item.get("price"))),
        "Time (UTC candle): {}".format(_safe(item.get("candle_timestamp"))),
        "Score: {}/8".format(_safe(item.get("score"))),
        "15m change: {}%".format(_safe(item.get("change_15m_pct"))),
        "1h change: {}%".format(_safe(item.get("change_1h_pct"))),
        "4h change: {}%".format(_safe(item.get("change_4h_pct"))),
        "24h change: {}%".format(_safe(item.get("change_24h_pct"))),
        "5% trigger window: {}".format(_safe(item.get("trigger_window"))),
        "Volume ratio: {}x".format(_safe(item.get("volume_ratio"))),
    ]
    if item.get("warnings"):
        lines.append("Warning: {}".format(_safe("; ".join(item["warnings"][:2]))))
    return send_text("\n".join(lines))


def send_market_brief(brief):
    news = brief.get("news") or {}
    lines = [
        "<b>ASTRA — MARKET BRIEF</b>",
        "Market regime: {}".format(_safe(brief.get("overall"))),
        "News sentiment: {}".format(_safe(news.get("sentiment"))),
    ]
    if brief.get("summary"):
        lines.append(_safe(brief["summary"]))
    return send_text("\n".join(lines))


def send_listing_alert(item):
    lines = [
        "<b>ASTRA — BINANCE SPOT LISTING</b>",
        _safe(item.get("title")),
        "Status: {}".format(_safe(item.get("status"))),
    ]
    if item.get("url"):
        lines.append(_safe(item["url"]))
    return send_text("\n".join(lines))



def send_market_outcome(event):
    verdicts = {
        "SUCCESS": "✅ Direction confirmed",
        "WRONG_DIRECTION": "❌ Prediction was wrong",
        "NO_CLEAR_MOVE": "➖ No meaningful move",
    }
    direction = "PUMP / UP" if event.get("direction") == "UP" else "DUMP / DOWN"
    heading = "🚀 PUMP CONFIRMED" if event.get("direction") == "UP" else "📉 DUMP CONFIRMED"
    title = heading if event.get("kind") == "CONFIRMED" else "ASTRA — PUMP / DUMP RESULT"
    lines = [
        "<b>{}</b>".format(title),
        "Market: {}".format(_safe(event.get("symbol"))),
        "Original alert: {}".format(_safe(event.get("status"))),
        "Prediction: {}".format(direction),
        "Check after: {}".format(_safe(event.get("horizon"))),
        "Result: <b>{}</b>".format(verdicts.get(event.get("verdict"), _safe(event.get("verdict")))),
        "Alert price: <code>{}</code>".format(_safe(event.get("alert_price"))),
        "Checked price: <code>{}</code>".format(_safe(event.get("final_price"))),
        "Price change: <b>{}%</b>".format(_safe(event.get("change_pct"))),
        "Rule: success means at least 2% move in the predicted direction.",
    ]
    return send_text("\n".join(lines))
