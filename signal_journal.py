"""Persistent signal journal and outcome tracker. No exchange orders are ever placed."""
import json
import os
from datetime import datetime, timezone

JOURNAL_PATH = os.getenv("ASTRA_JOURNAL_PATH", "data/signals.jsonl")
STATE_PATH = os.getenv("ASTRA_STATE_PATH", "data/signal_state.json")
SIGNAL_TTL_HOURS = float(os.getenv("ASTRA_SIGNAL_TTL_HOURS", "24"))


def now():
    return datetime.now(timezone.utc).isoformat()


def read_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, json.JSONDecodeError):
        state = {}
    state.setdefault("active", {})
    state.setdefault("closed", [])
    state.setdefault("pending_notifications", {})
    return state


def write_state(state):
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    temporary = STATE_PATH + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, STATE_PATH)


def active_symbols():
    """Return symbols that still need monitoring, including those outside today's scan universe."""
    return sorted({item.get("symbol") for item in read_state()["active"].values() if item.get("symbol")})


def pending_notifications():
    return list(read_state()["pending_notifications"].values())


def mark_notification_sent(event_id):
    state = read_state()
    if event_id in state["pending_notifications"]:
        del state["pending_notifications"][event_id]
        write_state(state)


def _queue_event(state, item, kind, **details):
    event_id = "{}:{}".format(item["id"], kind)
    event = {
        "event_id": event_id,
        "signal_id": item["id"],
        "symbol": item["symbol"],
        "side": item["side"],
        "kind": kind,
        "entry": item.get("entry"),
        "stop_loss": item.get("stop_loss"),
        "created_at": now(),
    }
    event.update(details)
    state["pending_notifications"].setdefault(event_id, event)


def record_signal(signal):
    if signal.get("side") not in ("BUY", "SELL"):
        return False
    required = ("symbol", "entry", "stop_loss", "tp1", "signal_candle")
    if any(signal.get(key) is None for key in required):
        return False
    state = read_state()
    # Hard safety cap across repeated 5-minute scans, using UTC calendar day.
    daily_cap = max(1, int(os.getenv("ASTRA_MAX_SIGNALS_PER_UTC_DAY", "3")))
    today = datetime.now(timezone.utc).date()
    todays_signals = list(state["active"].values()) + list(state["closed"])
    sent_today = 0
    for existing in todays_signals:
        try:
            created = datetime.fromisoformat(
                str(existing.get("created_at", "")).replace("Z", "+00:00")
            )
            if created.astimezone(timezone.utc).date() == today:
                sent_today += 1
        except (ValueError, TypeError):
            continue
    if sent_today >= daily_cap:
        return False

    key = "{}:{}:{}".format(signal["symbol"], signal["side"], signal["signal_candle"])
    # Do not send a fresh-candle duplicate while the same symbol/direction
    # already has an active signal. Opposite-direction setups remain eligible.
    if any(
        item.get("symbol") == signal["symbol"] and item.get("side") == signal["side"]
        for item in state["active"].values()
    ):
        return False
    if key in state["active"] or any(item.get("id") == key for item in state["closed"]):
        return False
    item = dict(signal)
    item.update({
        "id": key,
        "status": "ACTIVE",
        "reached_targets": [],
        "created_at": now(),
    })
    state["active"][key] = item
    write_state(state)
    os.makedirs(os.path.dirname(JOURNAL_PATH) or ".", exist_ok=True)
    with open(JOURNAL_PATH, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    return True


def update_outcomes(symbol, candles):
    """Track every active signal for a symbol; return durable, retryable Telegram events.

    If a single OHLC candle touches both SL and an unhit TP, order is unknowable at
    this timeframe. Record AMBIGUOUS rather than inventing which level came first.
    """
    state = read_state()
    changed = False
    now_dt = datetime.now(timezone.utc)
    for key, item in list(state["active"].items()):
        if item.get("symbol") != symbol:
            continue
        try:
            created = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        except (KeyError, ValueError, TypeError):
            created = now_dt
        if (now_dt - created).total_seconds() >= SIGNAL_TTL_HOURS * 3600:
            item.update({"status": "EXPIRED", "closed_at": now(), "outcome": "TIME_EXPIRED"})
            _queue_event(state, item, "EXPIRED")
            state["closed"].append(item)
            del state["active"][key]
            changed = True
            continue
        if not candles:
            continue

        side = item["side"]
        stop = float(item["stop_loss"])
        targets = []
        for index in range(1, 5):
            value = item.get("tp{}".format(index))
            if value is not None:
                targets.append((index, float(value)))
        reached = set(item.get("reached_targets", []))
        start_ms = int(item.get("signal_candle_ms", 0) or 0)

        for candle in candles:
            ts, _open, high, low, _close, _volume = candle[:6]
            if int(ts) <= start_ms:
                continue
            high, low = float(high), float(low)
            stop_hit = low <= stop if side == "BUY" else high >= stop
            new_hits = [
                (index, target) for index, target in targets
                if index not in reached and (high >= target if side == "BUY" else low <= target)
            ]
            if stop_hit and new_hits:
                item.update({"status": "AMBIGUOUS", "closed_at": now(), "outcome": "SL_AND_TP_SAME_CANDLE"})
                _queue_event(state, item, "AMBIGUOUS", candle_timestamp_ms=int(ts),
                             note="SL and TP were both inside one 15m candle; hit order cannot be confirmed.")
                state["closed"].append(item)
                del state["active"][key]
                changed = True
                break
            if stop_hit:
                item.update({
                    "status": "STOPPED",
                    "exit_price": stop,
                    "closed_at": now(),
                    "outcome": "STOP_AFTER_TP" if reached else "STOP_FIRST",
                })
                _queue_event(state, item, "STOPPED", price=stop,
                             targets_already_hit=sorted(reached))
                state["closed"].append(item)
                del state["active"][key]
                changed = True
                break
            for index, target in new_hits:
                reached.add(index)
                item["reached_targets"] = sorted(reached)
                item["status"] = "TP{}".format(index)
                item["last_target_price"] = target
                _queue_event(state, item, "TP{}".format(index), target=target,
                             reached_targets=sorted(reached))
                changed = True
            if targets and len(reached) == len(targets):
                item.update({"status": "TARGETS_COMPLETE", "closed_at": now(),
                             "outcome": "ALL_TARGETS_HIT"})
                state["closed"].append(item)
                del state["active"][key]
                changed = True
                break

    if changed:
        write_state(state)
    return [event for event in pending_notifications() if event.get("symbol") == symbol]


def summary():
    """Return outcome statistics and TP1-based win rate without counting unresolved cases."""
    state = read_state()
    all_items = list(state["active"].values()) + list(state["closed"])
    tp1_wins = sum(
        1 for item in all_items
        if 1 in (item.get("reached_targets") or [])
        or item.get("outcome") == "ALL_TARGETS_HIT"
    )
    sl_before_tp1 = sum(
        1 for item in state["closed"]
        if item.get("status") == "STOPPED"
        and 1 not in (item.get("reached_targets") or [])
        and item.get("outcome") == "STOP_FIRST"
    )
    resolved = tp1_wins + sl_before_tp1
    win_rate = round((tp1_wins / resolved) * 100, 2) if resolved else None
    stopped = sum(1 for item in state["closed"] if item.get("status") == "STOPPED")
    ambiguous = sum(1 for item in state["closed"] if item.get("status") == "AMBIGUOUS")
    expired = sum(1 for item in state["closed"] if item.get("status") == "EXPIRED")
    return {
        "active": len(state["active"]),
        "closed": len(state["closed"]),
        "tp1_wins": tp1_wins,
        "sl_before_tp1": sl_before_tp1,
        "resolved_for_win_rate": resolved,
        "win_rate_pct": win_rate,
        "all_targets_hit": sum(1 for item in state["closed"] if item.get("outcome") == "ALL_TARGETS_HIT"),
        "stopped": stopped,
        "ambiguous": ambiguous,
        "expired": expired,
        "pending_telegram_updates": len(state["pending_notifications"]),
    }
