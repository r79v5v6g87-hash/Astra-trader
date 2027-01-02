"""Independent Binance Alpha + Pump/Dump signal add-on for Astra.

Scans public USDT perpetual markets on WEEX and Binance. It never places
orders; it emits manual-only setups after SMC/price-action confirmation.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import ccxt
from multi_timeframe import analyze_timeframe

ALPHA_URL = (
    "https://www.binance.com/bapi/defi/v1/public/wallet-direct/"
    "buw/wallet/cex/alpha/all/token/list"
)
STATE_DIR = "data"
STATE_FILE = os.path.join(STATE_DIR, "alpha_pump_state.json")
JOURNAL_FILE = os.path.join(STATE_DIR, "alpha_pump_journal.jsonl")
OUTCOME_FILE = os.path.join(STATE_DIR, "alpha_pump_outcomes.json")
MAX_ALPHA_TOKENS = int(os.getenv("ASTRA_ALPHA_MAX_TOKENS", "500"))
MAX_MARKET_SYMBOLS = int(os.getenv("ASTRA_ALPHA_MAX_MARKET_SYMBOLS", "300"))
MAX_CANDIDATES = int(os.getenv("ASTRA_ALPHA_MAX_CANDIDATES", "80"))
MAX_ALERTS = int(os.getenv("ASTRA_ALPHA_MAX_ALERTS", "8"))
PUMP_CHANGE_PCT = float(os.getenv("ASTRA_PUMP_CHANGE_PCT", "3.0"))
DUMP_CHANGE_PCT = float(os.getenv("ASTRA_DUMP_CHANGE_PCT", "3.0"))
VOLUME_SPIKE = float(os.getenv("ASTRA_EVENT_VOLUME_SPIKE", "1.8"))
WATCH_CHANGE_PCT = float(os.getenv("ASTRA_EVENT_WATCH_CHANGE_PCT", "1.0"))
WATCH_VOLUME_SPIKE = float(os.getenv("ASTRA_EVENT_WATCH_VOLUME_SPIKE", "1.2"))
ALPHA_MIN_CHANGE_PCT = float(os.getenv("ASTRA_ALPHA_MIN_CHANGE_PCT", "1.5"))
ALPHA_MIN_VOLUME_SPIKE = float(os.getenv("ASTRA_ALPHA_MIN_VOLUME_SPIKE", "1.5"))
MIN_RATING = int(os.getenv("ASTRA_ALPHA_MIN_RATING", "7"))
REQUEST_TIMEOUT = 25


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return default


def save_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def append_jsonl(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")


def http_json(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 Astra-Trader-Alpha-Scanner",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_alpha_tokens():
    """Fetch the public Binance Alpha token directory; tolerate API schema variants."""
    payload = http_json(ALPHA_URL)
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise RuntimeError("Binance Alpha returned an unsuccessful response")
    rows = payload.get("data", [])
    if isinstance(rows, dict):
        rows = rows.get("tokens") or rows.get("list") or rows.get("data") or []
    if not isinstance(rows, list):
        raise RuntimeError("Unexpected Binance Alpha token-list format")
    tokens = {}
    for row in rows[:MAX_ALPHA_TOKENS]:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or row.get("tokenSymbol") or "").upper().strip()
        if not symbol or not symbol.isalnum():
            continue
        change = safe_float(row.get("percentChange24h", row.get("priceChangePercent")))
        volume = safe_float(row.get("volume24h", row.get("volume")))
        liquidity = safe_float(row.get("liquidity"))
        market_cap = safe_float(row.get("marketCap"))
        score = 0
        warnings = []
        if 3 <= change <= 18:
            score += 2
        elif change > 18:
            score += 1
            warnings.append("already extended: avoid chasing")
        elif change <= -12:
            warnings.append("sharp 24h decline: downside risk")
        if volume >= 100000:
            score += 2
        if liquidity >= 250000:
            score += 2
        elif 0 < liquidity < 50000:
            warnings.append("thin reported liquidity")
        if liquidity > 0 and volume / liquidity > 8:
            warnings.append("unusually high volume/liquidity: verify manipulation risk")
        if market_cap > 0 and liquidity > 0 and liquidity / market_cap < 0.01:
            warnings.append("liquidity small relative to reported market cap")
        if change > 35:
            warnings.append("pump-chase risk: wait for consolidation")
        status = "HIGH_RISK_WATCH" if len(warnings) >= 2 else ("ALPHA_WATCH" if score >= 5 else "MONITOR")
        verdict = "RESEARCH_BUY_CANDIDATE" if (
            score >= 5 and 0 <= change <= 18 and volume >= 100000
            and liquidity >= 250000 and not warnings
        ) else "DO_NOT_BUY_NOW"
        tokens[symbol] = {
            "symbol": symbol,
            "name": row.get("name") or row.get("tokenName") or symbol,
            "contract": row.get("contractAddress") or row.get("address"),
            "chain": row.get("chainId") or row.get("chain"),
            "listing_time": row.get("listingTime") or row.get("onlineTime"),
            "price": safe_float(row.get("price")),
            "change_24h_pct": change,
            "volume_24h": volume,
            "liquidity": liquidity,
            "market_cap": market_cap,
            "score": score,
            "status": status,
            "verdict": verdict,
            "warnings": warnings,
        }
    return tokens


def safe_float(value, default=0.0):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError):
        return default


def detect_market_event(exchange, symbol):
    """Fast anomaly + multi-timeframe pump/dump detector; alerts never depend on entry approval."""
    def closed_candles(timeframe, limit, minimum):
        try:
            rows = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
            rows = rows[:-1] if rows and len(rows) > 1 else []
            return rows if len(rows) >= minimum else []
        except Exception as error:
            print(f"Fast event data unavailable {symbol} {timeframe}: {error}")
            return []

    def pct_change(rows, bars_back):
        if len(rows) <= bars_back:
            return 0.0
        old = safe_float(rows[-1 - bars_back][4])
        new = safe_float(rows[-1][4])
        return (new / old - 1.0) * 100.0 if old > 0 else 0.0

    def median(values):
        clean = sorted(value for value in values if value > 0)
        if not clean:
            return 0.0
        middle = len(clean) // 2
        return clean[middle] if len(clean) % 2 else (clean[middle - 1] + clean[middle]) / 2.0

    # 1m candles expose the first abnormal activity; 15m candles preserve
    # the legacy 1h/4h/24h context. 5m is fetched only for fast candidates.
    one = closed_candles("1m", 80, 35)
    fifteen = closed_candles("15m", 120, 30)
    if not fifteen:
        return None

    last15 = fifteen[-1]
    close15 = safe_float(last15[4])
    open15 = safe_float(last15[1])
    if close15 <= 0 or open15 <= 0:
        return None

    change_15m = pct_change(fifteen, 1)
    change_1h = pct_change(fifteen, 4)
    change_4h = pct_change(fifteen, 16)
    change_24h = pct_change(fifteen, 96) if len(fifteen) >= 97 else None

    prior15 = fifteen[-21:-1]
    baseline15 = sum(safe_float(row[5]) for row in prior15) / max(len(prior15), 1)
    volume_ratio_15m = safe_float(last15[5]) / baseline15 if baseline15 > 0 else 0.0
    high15 = max(safe_float(row[2]) for row in prior15)
    low15 = min(safe_float(row[3]) for row in prior15)
    breakout15_up = close15 > high15
    breakout15_down = close15 < low15
    range15 = max(safe_float(last15[2]) - safe_float(last15[3]), 1e-12)
    body15 = abs(close15 - open15) / range15
    close_pos15 = (close15 - safe_float(last15[3])) / range15
    strong15_up = open15 < close15 and body15 >= 0.55 and close_pos15 >= 0.70
    strong15_down = close15 < open15 and body15 >= 0.55 and close_pos15 <= 0.30

    change_1m = change_3m = volume_ratio_1m = volume_ratio_3m = 0.0
    breakout1m_up = breakout1m_down = False
    strong1m_up = strong1m_down = False
    fast_rows_ok = bool(one)
    if one:
        last1 = one[-1]
        close1 = safe_float(last1[4])
        open1 = safe_float(last1[1])
        change_1m = pct_change(one, 1)
        change_3m = pct_change(one, 3)
        base_volumes = [safe_float(row[5]) for row in one[-33:-3]]
        baseline1 = median(base_volumes)
        volume_ratio_1m = safe_float(last1[5]) / baseline1 if baseline1 > 0 else 0.0
        recent3 = sum(safe_float(row[5]) for row in one[-3:])
        volume_ratio_3m = recent3 / (baseline1 * 3.0) if baseline1 > 0 else 0.0
        prior1 = one[-23:-3]
        if prior1:
            breakout1m_up = close1 > max(safe_float(row[2]) for row in prior1)
            breakout1m_down = close1 < min(safe_float(row[3]) for row in prior1)
        range1 = max(safe_float(last1[2]) - safe_float(last1[3]), 1e-12)
        body1 = abs(close1 - open1) / range1
        close_pos1 = (close1 - safe_float(last1[3])) / range1
        strong1m_up = open1 < close1 and body1 >= 0.55 and close_pos1 >= 0.70
        strong1m_down = close1 < open1 and body1 >= 0.55 and close_pos1 <= 0.30

    # Avoid extra API calls for quiet markets. 5m confirmation is requested
    # only after a meaningful 1m volume or price anomaly appears.
    fast_candidate = fast_rows_ok and (
        abs(change_3m) >= 0.35 or volume_ratio_3m >= 1.8
        or volume_ratio_1m >= 3.0 or breakout1m_up or breakout1m_down
    )
    change_5m = 0.0
    five_confirms_up = five_confirms_down = False
    if fast_candidate:
        five = closed_candles("5m", 30, 8)
        if five:
            change_5m = pct_change(five, 1)
            five_confirms_up = change_5m > 0.15
            five_confirms_down = change_5m < -0.15

    # Select direction from the earliest reliable movement; the slower
    # horizons confirm context but do not veto a legitimate early warning.
    volume_led_move = volume_ratio_3m >= 3.0 and abs(change_1m) >= 0.12
    fast_direction = 1 if (change_3m >= 0.35 or change_1m >= 0.25 or (volume_led_move and change_1m > 0)) else (
        -1 if (change_3m <= -0.35 or change_1m <= -0.25 or (volume_led_move and change_1m < 0)) else 0
    )
    if fast_direction == 0:
        if change_15m >= 1.0:
            fast_direction = 1
        elif change_15m <= -1.0:
            fast_direction = -1
    if fast_direction == 0:
        return None

    direction = "UP" if fast_direction > 0 else "DOWN"
    breakout = (breakout1m_up or breakout15_up) if direction == "UP" else (breakout1m_down or breakout15_down)
    strong_close = (strong1m_up or strong15_up) if direction == "UP" else (strong1m_down or strong15_down)
    five_confirms = five_confirms_up if direction == "UP" else five_confirms_down
    fifteen_confirms = change_15m > 0 if direction == "UP" else change_15m < 0
    hourly_confirms = change_1h > 0 if direction == "UP" else change_1h < 0

    fast_score = 0
    if abs(change_1m) >= 0.25 or abs(change_3m) >= 0.50: fast_score += 1
    if abs(change_3m) >= 1.00: fast_score += 1
    if volume_ratio_1m >= 3.0: fast_score += 1
    if volume_ratio_3m >= 2.0: fast_score += 2
    if volume_ratio_3m >= 4.0: fast_score += 1
    if breakout: fast_score += 1
    if strong_close: fast_score += 1
    if five_confirms: fast_score += 1
    if fifteen_confirms: fast_score += 1
    if hourly_confirms: fast_score += 1
    fast_score = min(fast_score, 8)

    # Keep the previous 5% multi-horizon confirmation rule, while adding
    # a separate earlier watch based on abnormal 1m/3m volume and price action.
    moves = {"15m": change_15m, "1h": change_1h, "4h": change_4h}
    if change_24h is not None:
        moves["24h"] = change_24h
    if direction == "UP":
        trigger_windows = {key: value for key, value in moves.items() if value >= 5.0}
        trigger_window, trigger_move = max(trigger_windows.items(), key=lambda x: x[1]) if trigger_windows else (None, 0.0)
        aligned_15m = change_15m > 0
        legacy_confirmed = bool(trigger_window and aligned_15m and max(volume_ratio_15m, volume_ratio_3m) >= 1.8 and (breakout or strong_close or five_confirms))
    else:
        trigger_windows = {key: value for key, value in moves.items() if value <= -5.0}
        trigger_window, trigger_move = min(trigger_windows.items(), key=lambda x: x[1]) if trigger_windows else (None, 0.0)
        aligned_15m = change_15m < 0
        legacy_confirmed = bool(trigger_window and aligned_15m and max(volume_ratio_15m, volume_ratio_3m) >= 1.8 and (breakout or strong_close or five_confirms))

    early_watch = bool(
        fast_score >= 4
        and (volume_ratio_3m >= 2.0 or volume_ratio_1m >= 3.0)
        and (abs(change_3m) >= 0.35 or breakout or (volume_ratio_3m >= 3.0 and abs(change_1m) >= 0.12))
    )
    legacy_watch = bool(abs(change_15m) >= 1.0 and volume_ratio_15m >= 1.2)
    if legacy_confirmed:
        status = "PUMP_CONFIRMED" if direction == "UP" else "DUMP_CONFIRMED"
        if not trigger_window:
            trigger_window = "fast-flow"
    elif early_watch:
        status = "PUMP EARLY WATCH" if direction == "UP" else "DUMP EARLY WATCH"
        trigger_window = "1m/3m"
        trigger_move = change_3m
    elif legacy_watch and aligned_15m:
        status = "PUMP WATCH" if direction == "UP" else "DUMP WATCH"
        trigger_window = "15m"
        trigger_move = change_15m
    else:
        return None

    return {
        "event": "PUMP" if direction == "UP" else "DUMP",
        "status": status,
        "direction": direction,
        "score": fast_score,
        "price": close15,
        "change_1m_pct": round(change_1m, 2),
        "change_3m_pct": round(change_3m, 2),
        "change_5m_pct": round(change_5m, 2),
        "change_15m_pct": round(change_15m, 2),
        "change_1h_pct": round(change_1h, 2),
        "change_4h_pct": round(change_4h, 2),
        "change_24h_pct": round(change_24h, 2) if change_24h is not None else None,
        "trigger_window": trigger_window,
        "trigger_move_pct": round(trigger_move, 2),
        "volume_ratio": round(max(volume_ratio_15m, volume_ratio_3m), 2),
        "volume_ratio_1m": round(volume_ratio_1m, 2),
        "volume_ratio_3m": round(volume_ratio_3m, 2),
        "breakout": bool(breakout),
        "fast_score": fast_score,
        "candle_timestamp": int((one[-1] if one else last15)[0]),
        "warnings": (
            ["5% multi-horizon move with volume/price-action confirmation; not a guaranteed continuation or entry."]
            if legacy_confirmed else
            ["Early anomaly watch from 1m/3m activity; confirmation still required before any trade."]
        ),
    }


def build_symbol_map(exchange):
    markets = exchange.load_markets()
    mapping = {}
    for symbol, market in markets.items():
        if (
            market.get("active", True)
            and market.get("swap")
            and market.get("quote") == "USDT"
            and market.get("settle") in (None, "USDT")
        ):
            base = str(market.get("base") or "").upper()
            if base:
                mapping.setdefault(base, []).append(symbol)
    return mapping


def analyze_fast_setup(exchange, symbol, event):
    """Evaluate 5m and 15m entries, with trend confirmation above them.

    A 5m entry needs 15m confirmation; 1h must not oppose it.
    Both routes use moderate score, at least one volume/structure clue,
    and a minimum 1:1.5 risk/reward.
    """
    entry_5m = analyze_timeframe(exchange, symbol, "5m")
    entry_15m = analyze_timeframe(exchange, symbol, "15m")
    trend_1h = analyze_timeframe(exchange, symbol, "1h")

    candidates = []
    for timeframe, entry_tf in (("5m", entry_5m), ("15m", entry_15m)):
        side = entry_tf.get("signal")
        if side not in ("BUY", "SELL"):
            continue

        # 5m entries may proceed when 15m is neutral (WAIT), but never
        # against an explicit 15m opposite signal. The 1h veto remains below.
        if timeframe == "5m" and entry_15m.get("signal") in ("BUY", "SELL") and entry_15m.get("signal") != side:
            continue
        if trend_1h.get("signal") in ("BUY", "SELL") and trend_1h.get("signal") != side:
            continue

        score = safe_float(entry_tf.get("score"))
        reasons = entry_tf.get("reasons") or []
        reason_text = " ".join(str(x).lower() for x in reasons)
        has_volume = "volume" in reason_text
        structure_terms = (
            "break of structure", "change of character",
            "liquidity sweep", "order block", "fair value gap",
            "bos", "choch", "sweep"
        )
        has_structure = any(term in reason_text for term in structure_terms)
        if score < 7 or not (has_volume or has_structure):
            continue

        entry = entry_tf.get("price")
        stop_loss = entry_tf.get("stop_loss")
        take_profit = entry_tf.get("take_profit")
        if any(value is None for value in (entry, stop_loss, take_profit)):
            continue
        try:
            entry, stop_loss, take_profit = map(float, (entry, stop_loss, take_profit))
        except (TypeError, ValueError):
            continue
        risk = entry - stop_loss if side == "BUY" else stop_loss - entry
        reward = take_profit - entry if side == "BUY" else entry - take_profit
        if risk <= 0 or reward <= 0:
            continue
        rr = reward / risk
        if rr < 2.0:
            continue

        candidates.append({
            "signal": side,
            "score": score,
            "buy_votes": 1 if side == "BUY" else 0,
            "sell_votes": 1 if side == "SELL" else 0,
            "buy_score": score if side == "BUY" else 0,
            "sell_score": score if side == "SELL" else 0,
            "trade_plan": {
                "entry": entry,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "risk_reward": round(rr, 2),
                "entry_timeframe": timeframe,
            },
            "timeframes": {"5m": entry_5m, "15m": entry_15m, "1h": trend_1h},
            "reasons": reasons,
        })

    if candidates:
        # Prefer 5m only when its strict higher-timeframe trend agreement passed.
        candidates.sort(key=lambda x: (
            x["score"], x["trade_plan"]["risk_reward"],
            1 if x["trade_plan"]["entry_timeframe"] == "5m" else 0
        ), reverse=True)
        return candidates[0], None

    if entry_5m.get("signal") in ("BUY", "SELL"):
        if entry_15m.get("signal") in ("BUY", "SELL") and entry_15m.get("signal") != entry_5m.get("signal"):
            return None, "5m rejected: 15m trend opposes entry"
        if trend_1h.get("signal") in ("BUY", "SELL") and trend_1h.get("signal") != entry_5m.get("signal"):
            return None, "5m rejected: 1h trend opposes entry"
        return None, "5m rejected: score/volume-or-structure/plan/RR filter"
    if entry_15m.get("signal") not in ("BUY", "SELL"):
        detail = entry_15m.get("reason") or (entry_15m.get("warnings") or ["No 5m or 15m entry signal"])[0]
        return None, "5m/15m: " + str(detail)
    if trend_1h.get("signal") in ("BUY", "SELL") and trend_1h.get("signal") != entry_15m.get("signal"):
        return None, f"15m rejected: 1h conflict ({trend_1h.get('signal')} vs {entry_15m.get('signal')})"
    return None, "15m rejected: score/volume-or-structure/plan/RR filter"


def score_setup(result, event, alpha_member):
    # Defensive guard: a rejected setup must never become a runtime error.
    if not isinstance(result, dict):
        return None
    side = result.get("signal")
    plan = result.get("trade_plan") or {}
    if side not in ("BUY", "SELL") or not plan:
        return None
    raw_score = safe_float(result.get("score"))
    rr = safe_float(plan.get("risk_reward"))
    if rr < 2.0 or raw_score < 7:
        return None

    rating = 7 if raw_score < 10 else 8 if raw_score < 13 else 9
    reasons = []
    if alpha_member:
        reasons.append("Binance Alpha token")
    if event and event.get("event"):
        reasons.append(event["event"] + " activity detected")
    if not reasons:
        reasons.append("Alpha token activity")
    return {
        "side": side,
        "rating": rating,
        "votes": 1,
        "average_score": round(raw_score, 2),
        "plan": plan,
        "source_reasons": reasons,
        "timeframes": result.get("timeframes", {}),
    }


def telegram_send(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TG_CHAT_ID")
    if not token or not chat_id:
        print("Telegram secrets missing; report will remain in Actions log.")
        return False
    body = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": "true",
    }).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    # Telegram is an alert channel, not a dependency of the market scan.
    # Retry transient network/API failures, then let the scan finish normally.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                result = json.loads(response.read().decode("utf-8"))
            if result.get("ok"):
                return True
            print("Telegram API rejected message:", result)
            return False
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as error:
            print(f"Telegram delivery attempt {attempt + 1}/3 failed: {error}")
            if attempt < 2:
                time.sleep(2 ** attempt)
    print("Telegram unavailable after retries; continuing scan without alert delivery.")
    return False


def fmt(value):
    return f"{safe_float(value):.8g}"


def signal_message(item):
    plan = item["plan"]
    return "\n".join([
        "ASTRA | ALPHA / PUMP-DUMP FUTURES SIGNAL",
        f'{item["venue"]} | {item["symbol"]} | {item["side"]} | RATING {item["rating"]}/10',
        "Source: " + ", ".join(item["source_reasons"]),
        f'Entry: {fmt(plan.get("entry"))}',
        f'Stop Loss: {fmt(plan.get("stop_loss"))}',
        f'TP1: {fmt(plan.get("take_profit"))}',
        f'Risk/Reward: 1:{fmt(plan.get("risk_reward"))}',
        f'Entry TF: {plan.get("entry_timeframe", "n/a")} | 1h opposite-signal check',
        f'SMC/PA average score: {item["average_score"]}',
        "Manual signal only — no order has been placed.",
    ])


def update_outcomes(exchanges, outcomes):
    """Track open signal plans using the originating exchange."""
    changed = False
    for row in outcomes:
        if row.get("status") != "OPEN":
            continue
        try:
            venue = row.get("venue", "WEEX")
            exchange = exchanges.get(venue)
            if exchange is None:
                continue
            ticker = exchange.fetch_ticker(row["symbol"])
            price = safe_float(ticker.get("last"))
            if price <= 0:
                continue
            row["last_price"] = price
            side = row["side"]
            sl = safe_float(row["stop_loss"])
            tp = safe_float(row["take_profit"])
            if side == "BUY":
                if price <= sl:
                    row["status"], row["exit_price"] = "STOP_LOSS", price
                elif price >= tp:
                    row["status"], row["exit_price"] = "TP1", price
            else:
                if price >= sl:
                    row["status"], row["exit_price"] = "STOP_LOSS", price
                elif price <= tp:
                    row["status"], row["exit_price"] = "TP1", price
            if row["status"] != "OPEN":
                row["closed_at"] = utc_now()
            row["updated_at"] = utc_now()
            changed = True
        except Exception as error:
            print("Outcome tracking error", row.get("symbol"), error)
    return changed


def performance_summary(outcomes):
    closed = [row for row in outcomes if row.get("status") in ("TP1", "STOP_LOSS")]
    wins = sum(row.get("status") == "TP1" for row in closed)
    losses = len(closed) - wins
    return {
        "closed": len(closed),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(100 * wins / len(closed), 1) if closed else None,
        "open": sum(row.get("status") == "OPEN" for row in outcomes),
    }


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    state = load_json(STATE_FILE, {"sent_keys": []})
    outcomes = load_json(OUTCOME_FILE, [])
    if not isinstance(outcomes, list):
        outcomes = []

    exchanges = {}
    # Use the dedicated Binance USDT-M futures adapter.
    for venue, exchange_class in (("WEEX", ccxt.weex), ("BINANCE", ccxt.binanceusdm)):
        try:
            exchanges[venue] = exchange_class({
                "enableRateLimit": True,
                "timeout": 30000,
                "options": {"defaultType": "swap"},
            })
            print(f"{venue} public futures connection initialized")
        except Exception as error:
            print(f"{venue} initialization failed: {error}")

    if not exchanges:
        raise RuntimeError("No supported exchange could be initialized")

    alpha_tokens = fetch_alpha_tokens()
    print(f"Binance Alpha tokens loaded: {len(alpha_tokens)}")

    # Analyze USDT-margined perpetuals on each venue. Binance spot-only
    # listings are excluded so every alert has a corresponding futures market.
    selected_rows = []
    venue_market_counts = {}
    for venue, exchange in exchanges.items():
        try:
            symbol_map = build_symbol_map(exchange)
            print(f"{venue} active USDT perpetual bases mapped: {len(symbol_map)}")
            all_tickers = exchange.fetch_tickers()
            venue_market_counts[venue] = 0
            market_rows = []
            for base, symbols in symbol_map.items():
                for symbol in symbols:
                    ticker = all_tickers.get(symbol) or {}
                    quote_volume = safe_float(ticker.get("quoteVolume"))
                    if quote_volume <= 0:
                        quote_volume = safe_float(ticker.get("baseVolume")) * safe_float(ticker.get("last"))
                    if quote_volume > 0:
                        market_rows.append((venue, symbol, base, ticker, quote_volume))
            market_rows.sort(key=lambda row: row[4], reverse=True)
            venue_rows = market_rows[:MAX_MARKET_SYMBOLS]
            selected_keys = {(row[0], row[1]) for row in venue_rows}
            for base in alpha_tokens:
                for symbol in symbol_map.get(base, []):
                    if (venue, symbol) not in selected_keys:
                        ticker = all_tickers.get(symbol) or {}
                        quote_volume = safe_float(ticker.get("quoteVolume"))
                        if quote_volume <= 0:
                            quote_volume = safe_float(ticker.get("baseVolume")) * safe_float(ticker.get("last"))
                        if quote_volume > 0:
                            venue_rows.append((venue, symbol, base, ticker, quote_volume))
                            selected_keys.add((venue, symbol))
            selected_rows.extend((exchange, *row) for row in venue_rows)
            venue_market_counts[venue] = len(venue_rows)
        except Exception as error:
            print(f"{venue} market discovery error: {error}")

    print("Successfully scanned venues: " + (", ".join(venue for venue, count in venue_market_counts.items() if count > 0) or "none"))
    for venue in exchanges:
        if venue not in venue_market_counts:
            print(f"{venue} scan unavailable: market discovery or ticker retrieval failed")
    print(f"Total selected venue/contract pairs: {len(selected_rows)}")
    candidates = []
    diagnostics = {
        "market_pairs": len(selected_rows),
        "event_candidates": 0,
        "alpha_candidates": 0,
        "rejected": {},
        "unsupported_markets": 0,
        "analysis_errors": 0,
    }
    event_cache = {}
    for exchange, venue, symbol, base, ticker, quote_volume in selected_rows:
        try:
            alpha_member = base in alpha_tokens
            event = detect_market_event(exchange, symbol)
            event_cache[(venue, symbol)] = event
            pct = safe_float(ticker.get("percentage"))
            event_active = bool(event and event.get("event"))
            alpha_active = (
                alpha_member
                and abs(pct) >= ALPHA_MIN_CHANGE_PCT
                and event
                and event["volume_ratio"] >= min(ALPHA_MIN_VOLUME_SPIKE, WATCH_VOLUME_SPIKE)
            )
            if event_active:
                diagnostics["event_candidates"] += 1
            if alpha_active:
                diagnostics["alpha_candidates"] += 1
            if not event_active and not alpha_active:
                continue
            candidates.append({
                "venue": venue,
                "exchange": exchange,
                "base": base,
                "symbol": symbol,
                "token": alpha_tokens.get(base),
                "alpha_member": alpha_member,
                "event": event,
                "ticker": ticker,
                "volume": quote_volume,
            })
        except Exception as error:
            error_text = str(error)
            # Some WEEX-listed tokenized assets are not supported by its candle endpoint.
            if "-1142" in error_text or "Parameter 'symbol' is invalid" in error_text:
                diagnostics["unsupported_markets"] += 1
                print(f"Unsupported candle market skipped {venue} {symbol}: {error_text}")
            else:
                diagnostics["rejected"]["market data error"] = diagnostics["rejected"].get("market data error", 0) + 1
                print(f"Candidate data error {venue} {symbol}: {error_text}")

    # Independent Binance Alpha watch alerts: never wait for a futures setup.
    alpha_alerts_sent = 0
    alpha_keys = state.setdefault("alpha_sent_keys", [])
    alpha_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for token in sorted(alpha_tokens.values(), key=lambda x: (x.get("score", 0), x.get("volume_24h", 0)), reverse=True):
        if token.get("score", 0) < 5 or token.get("status") == "MONITOR":
            continue
        key = "|".join([token["symbol"], alpha_day])
        if key in alpha_keys:
            continue
        message = "\n".join([
            "ASTRA — BINANCE ALPHA WATCH",
            f'Token: {token["symbol"]}',
            f'Name: {token["name"]}',
            f'Status: {token["status"]}',
            f'Verdict: {token["verdict"]}',
            f'Current price: {fmt(token.get("price"))}',
            f'Score: {token.get("score", 0)}/10',
            f'24h change: {fmt(token.get("change_24h_pct"))}%',
            f'Volume: {fmt(token.get("volume_24h"))}',
            f'Liquidity: {fmt(token.get("liquidity"))}',
            "Watchlist screening, not a trade entry.",
        ])
        print("\n" + message)
        if telegram_send(message):
            alpha_alerts_sent += 1
            alpha_keys.append(key)
        if alpha_alerts_sent >= MAX_ALERTS:
            break
    state["alpha_sent_keys"] = alpha_keys[-5000:]

    # Pump/Dump alerts scan every selected market independently of Alpha membership
    # and independently of whether a futures setup is approved.
    event_alerts_sent = 0
    event_keys = state.setdefault("event_sent_keys", [])
    for exchange, venue, symbol, base, ticker, quote_volume in selected_rows:
        event = event_cache.get((venue, symbol))
        if not event:
            continue
        event_name = event.get("event")
        event_key = "|".join([venue, symbol, event_name, str(event.get("candle_timestamp", ""))])
        if event_key in event_keys:
            continue
        event_message = "\n".join([
            "ASTRA — PUMP / DUMP WATCH",
            f'{venue} | {symbol}',
            f'Status: {event.get("status")}',
            f'Direction: {event.get("direction")}',
            f'Price at alert: {fmt(event.get("price"))}',
            f'Time (UTC candle): {event.get("candle_timestamp")}',
            f'Score: {event.get("score")}/8',
            f'1m change: {fmt(event.get("change_1m_pct"))}%',
            f'3m change: {fmt(event.get("change_3m_pct"))}%',
            f'15m change: {fmt(event.get("change_15m_pct"))}%',
            f'1m/3m volume ratio: {fmt(event.get("volume_ratio_1m"))}x / {fmt(event.get("volume_ratio_3m"))}x',
            f'1h change: {fmt(event.get("change_1h_pct"))}%',
            f'4h change: {fmt(event.get("change_4h_pct"))}%',
            f'24h change: {fmt(event.get("change_24h_pct"))}%',
            f'5% trigger window: {event.get("trigger_window")}',
            f'Volume ratio: {fmt(event.get("volume_ratio"))}x',
            "Warning: " + "; ".join(event.get("warnings", [])[:2]),
        ])
        print("\n" + event_message)
        if telegram_send(event_message):
            event_alerts_sent += 1
            event_keys.append(event_key)
        if event_alerts_sent >= MAX_ALERTS:
            break
    state["event_sent_keys"] = event_keys[-5000:]

    candidates.sort(key=lambda row: (
        bool(row["event"] and row["event"].get("event")),
        row["volume"],
    ), reverse=True)
    candidates = candidates[:MAX_CANDIDATES]
    print(f"Alpha/event candidates for deeper analysis: {len(candidates)}")

    signals = []
    for index, candidate in enumerate(candidates, 1):
        venue, symbol = candidate["venue"], candidate["symbol"]
        print(f"[{index}/{len(candidates)}] Deep analysis: {venue} {symbol}")
        try:
            result, rejection = analyze_fast_setup(
                candidate["exchange"], symbol, candidate["event"]
            )
            if rejection:
                diagnostics["rejected"][rejection] = diagnostics["rejected"].get(rejection, 0) + 1
                print(f"Rejected {venue} {symbol}: {rejection}")
                continue
            setup = score_setup(result, candidate["event"], candidate["alpha_member"])
            if not setup or setup["rating"] < MIN_RATING:
                diagnostics["rejected"]["rating/score filter"] = diagnostics["rejected"].get("rating/score filter", 0) + 1
                continue
            item = {
                "venue": venue,
                "symbol": symbol,
                "side": setup["side"],
                "rating": setup["rating"],
                "votes": setup["votes"],
                "average_score": setup["average_score"],
                "plan": setup["plan"],
                "source_reasons": setup["source_reasons"],
                "event": candidate["event"],
                "volume": candidate["volume"],
                "created_at": utc_now(),
            }
            signals.append(item)
        except Exception as error:
            diagnostics["analysis_errors"] += 1
            print(f"Deep analysis error {venue} {symbol}: {error}")

    signals.sort(key=lambda row: (
        row["rating"], row["votes"],
        safe_float(row["plan"].get("risk_reward")),
        row["volume"],
    ), reverse=True)

    sent = 0
    for item in signals:
        plan = item["plan"]
        key = "|".join([
            item["venue"], item["symbol"], item["side"],
            str(plan.get("entry_timeframe")), str(int(time.time()) // 900),
        ])
        if key in state["sent_keys"]:
            continue
        message = signal_message(item)
        print("\n" + message)
        delivered = telegram_send(message)
        if not delivered:
            # Do not mark an undelivered alert as sent; the next scan can retry it.
            continue
        sent += 1
        state["sent_keys"].append(key)
        outcomes.append({
            "venue": item["venue"],
            "symbol": item["symbol"],
            "side": item["side"],
            "entry": safe_float(plan.get("entry")),
            "stop_loss": safe_float(plan.get("stop_loss")),
            "take_profit": safe_float(plan.get("take_profit")),
            "risk_reward": safe_float(plan.get("risk_reward")),
            "source": item["venue"] + " | BINANCE_ALPHA + " + "+".join(item["source_reasons"]),
            "rating": item["rating"],
            "status": "OPEN",
            "created_at": item["created_at"],
            "updated_at": item["created_at"],
        })
        append_jsonl(JOURNAL_FILE, item)
        if sent >= MAX_ALERTS:
            break

    # Bound state size while retaining recent deduplication keys.
    state["sent_keys"] = state.get("sent_keys", [])[-5000:]
    update_outcomes(exchanges, outcomes)
    save_json(STATE_FILE, state)
    save_json(OUTCOME_FILE, outcomes)

    summary = performance_summary(outcomes)
    report = (
        "ASTRA | ALPHA / PUMP-DUMP REVIEW\n"
        f"Alpha tokens: {len(alpha_tokens)}\n"
        f"Venues scanned: {', '.join(venue for venue, count in venue_market_counts.items() if count > 0) or 'none'}\n"
        f"Venue market counts: " + (", ".join(f"{venue}={count}" for venue, count in venue_market_counts.items()) or "none") + "\n"
        f"Market pairs checked: {diagnostics['market_pairs']}\n"
        f"Event candidates: {diagnostics['event_candidates']} | Alpha candidates: {diagnostics['alpha_candidates']}\n"
        f"Candidates analyzed: {len(candidates)}\n"
        f"Confirmed setups: {len(signals)}\n"
        f"New futures signals sent: {sent}\n"
        f"Pump/Dump event alerts sent: {event_alerts_sent} | Binance Alpha watch alerts sent: {alpha_alerts_sent}\n"
        f'Open tracked: {summary["open"]}\n'
        f'Closed TP1: {summary["wins"]} | SL: {summary["losses"]}\n'
        f'Observed TP1 hit rate: {summary["win_rate_pct"] if summary["win_rate_pct"] is not None else "n/a"}%\n'
        "Rejection reasons: " + (", ".join(f"{k}={v}" for k, v in sorted(diagnostics["rejected"].items())) or "none") + "\n"
        f"Unsupported candle markets skipped: {diagnostics['unsupported_markets']}\n"
        f"Analysis errors: {diagnostics['analysis_errors']}\n"
        "Performance is based on periodic ticker observations, not guaranteed intrabar fills."
    )
    print("\n" + report)
    # Always deliver a concise run report where Telegram is configured.
    if sent == 0 and event_alerts_sent == 0 and alpha_alerts_sent == 0:
        telegram_send(report)


if __name__ == "__main__":
    main()
