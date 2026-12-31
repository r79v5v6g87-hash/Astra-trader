"""High-quality pump/dump detector based on closed 15m candles."""
import pandas as pd

MIN_MOVE_PCT = 5.0
MIN_VOLUME_RATIO = 1.8


def analyze_market_watch(candles, symbol=None):
    """Return only strong pump/dump moves of at least 5% on a measured horizon.

    A move must be directionally active on the latest closed 15m candle,
    show unusual volume, and have either a range breakout or strong candle close.
    """
    if candles is None:
        return None
    if isinstance(candles, pd.DataFrame):
        df = candles.copy()
    else:
        if len(candles) < 30:
            return None
        df = pd.DataFrame(
            candles,
            columns=["timestamp", "open", "high", "low", "close", "volume"],
        )

    required = ["open", "high", "low", "close", "volume"]
    if any(col not in df.columns for col in required) or len(df) < 30:
        return None
    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.replace([float("inf"), -float("inf")], float("nan"))
    df = df.dropna(subset=required).reset_index(drop=True)
    if len(df) < 30 or (df["close"] <= 0).any():
        return None

    last = df.iloc[-1]
    previous = df.iloc[-2]
    prior = df.iloc[-21:-1]
    baseline_volume = float(prior["volume"].mean())
    if baseline_volume <= 0:
        return None

    close = float(last["close"])
    price_15m = (close / float(previous["close"]) - 1.0) * 100.0
    price_1h = (close / float(df.iloc[-5]["close"]) - 1.0) * 100.0 if len(df) >= 5 else 0.0
    price_4h = (close / float(df.iloc[-17]["close"]) - 1.0) * 100.0 if len(df) >= 17 else 0.0
    price_24h = (close / float(df.iloc[-97]["close"]) - 1.0) * 100.0 if len(df) >= 97 else None
    volume_ratio = float(last["volume"]) / baseline_volume

    prior_high = float(prior["high"].max())
    prior_low = float(prior["low"].min())
    breakout_up = close > prior_high
    breakout_down = close < prior_low

    candle_range = max(float(last["high"]) - float(last["low"]), 1e-12)
    body_ratio = abs(close - float(last["open"])) / candle_range
    close_position = (close - float(last["low"])) / candle_range

    moves = {"15m": price_15m, "1h": price_1h, "4h": price_4h}
    if price_24h is not None:
        moves["24h"] = price_24h

    # Require at least 5% on one measured horizon and continued movement
    # in the same direction on the latest closed 15m candle.
    pump_windows = {name: value for name, value in moves.items() if value >= MIN_MOVE_PCT}
    dump_windows = {name: value for name, value in moves.items() if value <= -MIN_MOVE_PCT}

    direction = None
    trigger_window = None
    trigger_move = 0.0
    if pump_windows and price_15m > 0:
        direction = "UP"
        trigger_window, trigger_move = max(pump_windows.items(), key=lambda item: item[1])
    elif dump_windows and price_15m < 0:
        direction = "DOWN"
        trigger_window, trigger_move = min(dump_windows.items(), key=lambda item: item[1])
    else:
        return None

    # Reject ordinary-volume moves and candles without convincing follow-through.
    strong_close = (
        body_ratio >= 0.60 and
        (close_position >= 0.65 if direction == "UP" else close_position <= 0.35)
    )
    breakout = breakout_up if direction == "UP" else breakout_down
    if volume_ratio < MIN_VOLUME_RATIO or not (breakout or strong_close):
        return None

    score = 0
    if abs(price_15m) >= 1.5:
        score += 1
    if abs(price_15m) >= 3.0:
        score += 1
    score += 2 if trigger_window in ("15m", "1h") else 1
    if volume_ratio >= 1.8:
        score += 1
    if volume_ratio >= 2.8:
        score += 1
    if breakout:
        score += 1
    if strong_close:
        score += 1

    # Keep the bar high: only confirmed high-quality candidates are returned.
    if score < 5:
        return None

    status = "PUMP_CONFIRMED" if direction == "UP" else "DUMP_CONFIRMED"
    return {
        "symbol": symbol or "?",
        "status": status,
        "direction": direction,
        "score": score,
        "price": close,
        "change_15m_pct": round(price_15m, 2),
        "change_1h_pct": round(price_1h, 2),
        "change_4h_pct": round(price_4h, 2),
        "change_24h_pct": round(price_24h, 2) if price_24h is not None else None,
        "trigger_window": trigger_window,
        "trigger_move_pct": round(trigger_move, 2),
        "volume_ratio": round(volume_ratio, 2),
        "breakout": bool(breakout),
        "candle_timestamp": int(last["timestamp"]) if "timestamp" in df.columns else None,
        "warnings": [
            "At least 5% movement plus volume/price-action confirmation; still a market alert, not a guaranteed continuation or trade entry."
        ],
    }
