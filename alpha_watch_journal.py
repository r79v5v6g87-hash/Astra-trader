"""Track Binance Alpha alerts against prices observed strictly after alert time."""
import json
import os
import time

PATH = "data/alpha_watch_outcomes.json"
HORIZONS = (("1H", 3600), ("4H", 14400), ("24H", 86400))
SUCCESS_PCT = 20.0
WRONG_PCT = -5.0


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


def record_alpha_alert(item, now=None):
    price = item.get("price")
    token_id = str(item.get("token_id") or item.get("symbol") or "").strip()
    if not token_id:
        return False
    try:
        price = float(price)
    except (TypeError, ValueError):
        return False
    if price <= 0:
        return False
    now = float(now if now is not None else time.time())
    data = _read()
    # One active tracking record per token alert; do not reset an existing one.
    key = token_id
    if key in data and not all(h in data[key].get("reported", []) for h, _ in HORIZONS):
        return False
    data[key] = {
        "token_id": token_id, "symbol": item.get("symbol"),
        "name": item.get("name"), "alert_price": price,
        "alert_timestamp": now, "reported": [],
    }
    _write(data)
    return True


def evaluate_alpha(rows, now=None):
    now = float(now if now is not None else time.time())
    by_id = {}
    for row in rows or []:
        token_id = str(row.get("token_id") or row.get("symbol") or "").strip()
        try:
            price = float(row.get("price"))
        except (TypeError, ValueError):
            continue
        if token_id and price > 0:
            by_id[token_id] = price

    data = _read()
    events = []
    for token_id, item in list(data.items()):
        current = by_id.get(token_id)
        if current is None:
            continue
        start = float(item.get("alert_timestamp", now))
        base = float(item.get("alert_price", 0) or 0)
        if base <= 0:
            continue
        reported = set(item.get("reported", []))
        for label, seconds in HORIZONS:
            if label in reported or now < start + seconds:
                continue
            change = (current / base - 1.0) * 100.0
            verdict = "SUCCESS" if change >= SUCCESS_PCT else (
                "WRONG_DIRECTION" if change <= WRONG_PCT else "NO_CLEAR_MOVE"
            )
            events.append({
                "symbol": item.get("symbol"), "name": item.get("name"),
                "horizon": label, "alert_price": base,
                "final_price": current, "change_pct": round(change, 2),
                "verdict": verdict,
            })
            reported.add(label)
        item["reported"] = sorted(reported)
    if data:
        _write(data)
    return events
