"""Rule-based pump/dump and breakout watch. Alerts are observations, not predictions."""
import math
import pandas as pd


def analyze_market_watch(candles, symbol=None):
    """Analyze closed 15m candles; require volume and price confirmation."""
    if candles is None:
        return None
    if isinstance(candles, pd.DataFrame):
        df = candles.copy()
    else:
        if len(candles) < 30:
            return None
        df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
    required = ["open", "high", "low", "close", "volume"]
    if any(col not in df.columns for col in required) or len(df) < 30:
        return None
    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.replace([float("inf"), -float("inf")], float("nan")).dropna(subset=required)
    if len(df) < 30 or (df["close"] <= 0).any():
        return None

    last = df.iloc[-1]
    previous = df.iloc[-2]
    prior = df.iloc[-21:-1]
    baseline_volume = float(prior["volume"].mean())
    if baseline_volume <= 0:
        return None

    price_15m = (float(last["close"]) / float(previous["close"]) - 1) * 100
    price_1h = (float(last["close"]) / float(df.iloc[-5]["close"]) - 1) * 100
    volume_ratio = float(last["volume"]) / baseline_volume
    prior_high = float(prior["high"].max())
    prior_low = float(prior["low"].min())
    breakout_up = float(last["close"]) > prior_high
    breakout_down = float(last["close"]) < prior_low
    body = abs(float(last["close"]) - float(last["open"]))
    candle_range = max(float(last["high"]) - float(last["low"]), 1e-12)
    body_ratio = body / candle_range
    close_position = (float(last["close"]) - float(last["low"])) / candle_range

    pump_score = 0
    dump_score = 0
    if price_15m >= 1.5: pump_score += 1
    if price_15m >= 3.0: pump_score += 1
    if price_1h >= 3.0: pump_score += 1
    if volume_ratio >= 1.8: pump_score += 1
    if volume_ratio >= 2.8: pump_score += 1
    if breakout_up: pump_score += 1
    if body_ratio >= 0.60 and close_position >= 0.75: pump_score += 1

    if price_15m <= -1.5: dump_score += 1
    if price_15m <= -3.0: dump_score += 1
    if price_1h <= -3.0: dump_score += 1
    if volume_ratio >= 1.8: dump_score += 1
    if volume_ratio >= 2.8: dump_score += 1
    if breakout_down: dump_score += 1
    if body_ratio >= 0.60 and close_position <= 0.25: dump_score += 1

    status = None
    direction = None
    score = 0
    if pump_score >= 5 and price_15m > 0:
        status, direction, score = "PUMP_CONFIRMED", "UP", pump_score
    elif dump_score >= 5 and price_15m < 0:
        status, direction, score = "DUMP_CONFIRMED", "DOWN", dump_score
    elif pump_score >= 3 and price_15m > 0:
        status, direction, score = "EARLY_PUMP_WATCH", "UP", pump_score
    elif dump_score >= 3 and price_15m < 0:
        status, direction, score = "EARLY_DUMP_WATCH", "DOWN", dump_score
    # Earlier heads-up: modest directional movement plus unusual volume and
    # candle strength/breakout. This is deliberately labelled PREWATCH.
    elif (price_15m >= 0.4 and volume_ratio >= 1.4
          and (close_position >= 0.70 or breakout_up)):
        status, direction, score = "PUMP_PREWATCH", "UP", 2
    elif (price_15m <= -0.4 and volume_ratio >= 1.4
          and (close_position <= 0.30 or breakout_down)):
        status, direction, score = "DUMP_PREWATCH", "DOWN", 2
    if not status:
        return None

    # Very thin candles/low volume are not elevated to confirmed status.
    if status.endswith("CONFIRMED") and volume_ratio < 1.8:
        status = "EARLY_PUMP_WATCH" if direction == "UP" else "EARLY_DUMP_WATCH"
    return {
        "symbol": symbol or "?",
        "status": status,
        "direction": direction,
        "score": score,
        "price": float(last["close"]),
        "change_15m_pct": round(price_15m, 2),
        "change_1h_pct": round(price_1h, 2),
        "volume_ratio": round(volume_ratio, 2),
        "breakout": bool(breakout_up if direction == "UP" else breakout_down),
        "candle_timestamp": int(last["timestamp"]) if "timestamp" in df.columns else None,
        "warnings": ["Early pump/dump watch only; this is not a confirmed move or a trade entry. False signals are possible."]
    }
