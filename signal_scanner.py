import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import ccxt

from multi_timeframe import analyze_all_timeframes

MAX_SYMBOLS = int(os.getenv("MAX_SYMBOLS", "30"))
MAX_SIGNALS = int(os.getenv("MAX_SIGNALS", "8"))
TIMEFRAMES = ["5m", "15m", "1h", "4h"]


def telegram_send(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TG_CHAT_ID")
    if not token or not chat_id:
        raise RuntimeError(
            "Telegram secrets missing. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID "
            "(or TG_BOT_TOKEN and TG_CHAT_ID) in GitHub Actions Secrets."
        )
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": "true"
    }).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read().decode())
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected message: " + str(result))
    return True


def fmt(value):
    try:
        return f"{float(value):.8g}"
    except (TypeError, ValueError):
        return "n/a"


def main():
    exchange = ccxt.weex({
        "enableRateLimit": True,
        "timeout": 30000,
        "options": {"defaultType": "swap"}
    })
    markets = exchange.load_markets()
    tickers = exchange.fetch_tickers()

    candidates = []
    for symbol, market in markets.items():
        if not market.get("active", True):
            continue
        if not market.get("swap") or market.get("quote") != "USDT":
            continue
        ticker = tickers.get(symbol) or {}
        quote_volume = ticker.get("quoteVolume")
        if quote_volume is None:
            base_volume = ticker.get("baseVolume") or 0
            last = ticker.get("last") or 0
            quote_volume = float(base_volume) * float(last)
        try:
            volume = float(quote_volume or 0)
        except (TypeError, ValueError):
            continue
        if volume > 0:
            candidates.append((symbol, volume, ticker))

    candidates.sort(key=lambda row: row[1], reverse=True)
    selected = candidates[:MAX_SYMBOLS]
    signals = []
    errors = []

    for index, (symbol, volume, ticker) in enumerate(selected, start=1):
        print(f"[{index}/{len(selected)}] Analyzing {symbol}, 24h quote volume={volume:.0f}")
        try:
            result = analyze_all_timeframes(exchange, symbol)
            side = result.get("signal")
            plan = result.get("trade_plan")
            if side not in ("BUY", "SELL") or not plan:
                continue
            votes = (result.get("buy_votes", 0) if side == "BUY"
                     else result.get("sell_votes", 0))
            raw_score = (result.get("buy_score", 0) if side == "BUY"
                         else result.get("sell_score", 0))
            average_score = raw_score / max(votes, 1)

            # Setup-quality grade, not a probability of winning.
            if average_score >= 17:
                rating = 10
            elif average_score >= 14:
                rating = 9
            elif average_score >= 11:
                rating = 8
            elif average_score >= 8:
                rating = 7
            else:
                continue

            signals.append({
                "symbol": symbol,
                "side": side,
                "plan": plan,
                "votes": votes,
                "rating": rating,
                "average_score": average_score,
                "volume": volume,
                "change": ticker.get("percentage")
            })
        except Exception as error:
            errors.append(f"{symbol}: {error}")
            print("Analysis error:", symbol, error)

    signals.sort(key=lambda item: (
        item["rating"], item["votes"],
        float(item["plan"].get("risk_reward") or 0), item["volume"]
    ), reverse=True)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    movers = sorted(
        [(s, t.get("percentage")) for s, _, t in selected
         if t.get("percentage") is not None],
        key=lambda item: float(item[1])
    )
    top_up = movers[-3:][::-1]
    top_down = movers[:3]

    lines = [
        "ASTRA | WEEX USDT PERPETUAL SCAN",
        f"Time: {now}",
        f"Markets scanned: {len(selected)} / top {MAX_SYMBOLS} by 24h quote volume",
        "Method: SMC + price structure + multi-timeframe confirmation",
        "Scan cadence: every 30 minutes, all day (GitHub Actions schedule).",
        "Rating: 7-10 setup-quality grade, NOT a win probability.",
        "SMC + Price Action lead; indicators are confirmation only.",
        ""
    ]

    if signals:
        lines.append(f"CONFIRMED SETUPS: {min(len(signals), MAX_SIGNALS)}")
        for item in signals[:MAX_SIGNALS]:
            p = item["plan"]
            change = item["change"]
            change_text = f"{float(change):+.2f}%" if change is not None else "n/a"
            lines.extend([
                f"\n{item['side']} | {item['symbol']} | RATING {item['rating']}/10 | 24h {change_text}",
                f"Entry: {fmt(p.get('entry'))}",
                f"Stop Loss: {fmt(p.get('stop_loss'))}",
                f"Take Profit: {fmt(p.get('take_profit'))}",
                f"Risk/Reward: 1:{fmt(p.get('risk_reward'))}",
                f"Entry TF: {p.get('entry_timeframe', 'n/a')} | votes: {item['votes']}/4 | avg SMC/PA score: {item['average_score']:.1f}"
            ])
    else:
        lines.append("NO CONFIRMED LONG/SHORT SETUP THIS SCAN.")
        lines.append("No forced trades: waiting is safer than inventing a signal.")

    if top_up:
        lines.append("\n24H TOP GAINERS (watchlist, not trade signals):")
        lines.extend(f"{s}: {float(p):+.2f}%" for s, p in top_up)
    if top_down:
        lines.append("\n24H TOP LOSERS (watchlist, not trade signals):")
        lines.extend(f"{s}: {float(p):+.2f}%" for s, p in top_down)
    if errors:
        lines.append(f"\nAnalysis errors: {len(errors)} (see GitHub Actions log).")

    lines.append("\nDEMO/ANALYSIS ONLY — verify manually; not financial advice.")
    message = "\n".join(lines)
    print(message)
    telegram_send(message)
    print("Telegram delivery confirmed.")


if __name__ == "__main__":
    main()
