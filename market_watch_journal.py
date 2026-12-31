"""Track pump/dump watch alerts and verify their direction after fixed horizons."""
import json
import os
from datetime import datetime, timezone

PATH = "data/market_watch_outcomes.json"
HORIZONS = (("1H", 3600), ("4H", 14400), ("24H", 86400))
MIN_MOVE_PCT = 5.0


def _read():
    try:
        with open(PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data):
    os.makedirs("data", exist_ok=True)
    temp = PATH + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(temp, PATH)


def record_watch(item):
    """Persist the exact alert candle and its reference close, once per candle."""
    if not item or item.get("direction") not in ("UP", "DOWN"):
        return False
    timestamp = item.get("candle_timestamp")
    price = item.get("price")
    if timestamp is None or price is None or float(price) <= 0:
        return False
    key = "{}:{}:{}".format(item.get("symbol"), item["direction"], int(timestamp))
    data = _read()
    if key in data:
        return False
    data[key] = {
        "symbol": item.get("symbol"), "direction": item["direction"],
        "status": item.get("status"), "score": item.get("score"),
        "alert_timestamp_ms": int(timestamp), "alert_price": float(price),
        "reported": [], "created_at": datetime.now(timezone.utc).isoformat()
    }
    _write(data)
    return True


def evaluate_watches(symbol, candles):
    """Confirm a pump/dump once a closed 15m candle moves 5%, then send
    scheduled 1H/4H/24H follow-up reports."""
    if not candles:
        return []
    data = _read()
    events = []
    for key, item in list(data.items()):
        if item.get("symbol") != symbol:
            continue
        start = int(item["alert_timestamp_ms"])
        alert_price = float(item["alert_price"])
        reported = set(item.get("reported", []))
        # The alert candle is already the reference close; never use it to validate itself.
        # CCXT timestamps are candle OPEN times, so only strictly later candles count.
        after_alert = [c for c in candles if int(c[0]) > start]
        if "CONFIRMED" not in reported:
            for candle in after_alert:
                final_price = float(candle[4])
                change = (final_price / alert_price - 1.0) * 100.0
                reached = change >= MIN_MOVE_PCT if item["direction"] == "UP" else change <= -MIN_MOVE_PCT
                if reached:
                    events.append({
                        "symbol": symbol, "direction": item["direction"], "status": item.get("status"),
                        "horizon": "EARLY CONFIRMATION", "alert_price": alert_price,
                        "final_price": final_price, "change_pct": round(change, 2),
                        "verdict": "SUCCESS", "score": item.get("score"), "kind": "CONFIRMED"
                    })
                    reported.add("CONFIRMED")
                    break
        for label, seconds in HORIZONS:
            if label in reported:
                continue
            due = start + seconds * 1000
            eligible = [c for c in candles if int(c[0]) >= due]
            if not eligible:
                continue
            candle = eligible[0]
            final_price = float(candle[4])
            change = (final_price / alert_price - 1.0) * 100.0
            direction_ok = change >= MIN_MOVE_PCT if item["direction"] == "UP" else change <= -MIN_MOVE_PCT
            opposite = change <= -MIN_MOVE_PCT if item["direction"] == "UP" else change >= MIN_MOVE_PCT
            verdict = "SUCCESS" if direction_ok else "WRONG_DIRECTION" if opposite else "NO_CLEAR_MOVE"
            events.append({
                "symbol": symbol, "direction": item["direction"], "status": item.get("status"),
                "horizon": label, "alert_price": alert_price,
                "final_price": final_price, "change_pct": round(change, 2),
                "verdict": verdict, "score": item.get("score")
            })
            reported.add(label)
        item["reported"] = sorted(reported)
    if data:
        _write(data)
    return events
