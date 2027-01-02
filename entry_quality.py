"""Conservative 5m entry validation to reduce late/chased signal entries."""
import math


def evaluate_entry_quality(candles, side):
    """Require a directional rejection near EMA20 and reject overextended candles.

    Input candles are closed CCXT OHLCV rows. This is a timing filter only;
    it does not create a signal or change the 15m/1h/4h directional decision.
    """
    if side not in ("BUY", "SELL"):
        return {"ok": False, "reason": "invalid_entry_direction"}
    if not candles or len(candles) < 30:
        return {"ok": False, "reason": "insufficient_5m_entry_history"}

    rows = candles[-40:]
    closes = [float(row[4]) for row in rows]
    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    opens = [float(row[1]) for row in rows]
    if not all(math.isfinite(x) and x > 0 for x in closes):
        return {"ok": False, "reason": "invalid_5m_entry_data"}

    # EMA20 with the standard recursive smoothing.
    alpha = 2.0 / 21.0
    ema = closes[0]
    for value in closes[1:]:
        ema = alpha * value + (1.0 - alpha) * ema

    true_ranges = []
    for i in range(1, len(rows)):
        true_ranges.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        ))
    atr_values = true_ranges[-14:]
    atr = sum(atr_values) / len(atr_values) if atr_values else 0.0
    if not math.isfinite(atr) or atr <= 0:
        return {"ok": False, "reason": "invalid_5m_entry_atr"}

    last = rows[-1]
    open_price, high, low, close = map(float, last[1:5])
    candle_range = max(high - low, 1e-12)
    body_atr = abs(close - open_price) / atr
    if side == "BUY":
        extension_atr = (close - ema) / atr
        directional = close > open_price and (close - low) / candle_range >= 0.58
        retest = low <= ema + 0.30 * atr and close >= ema
        recent_level = max(highs[-9:-1])
        reclaimed_level = low <= recent_level + 0.20 * atr and close > recent_level
    else:
        extension_atr = (ema - close) / atr
        directional = close < open_price and (close - low) / candle_range <= 0.42
        retest = high >= ema - 0.30 * atr and close <= ema
        recent_level = min(lows[-9:-1])
        reclaimed_level = high >= recent_level - 0.20 * atr and close < recent_level

    details = {
        "ema20": float(ema),
        "atr_5m": float(atr),
        "extension_atr": round(float(extension_atr), 3),
        "trigger_body_atr": round(float(body_atr), 3),
        "retest_ema20": bool(retest),
        "retest_breakout_level": bool(reclaimed_level),
    }
    if extension_atr > 1.50:
        return {"ok": False, "reason": "5m_entry_overextended_from_ema20", **details}
    if body_atr > 1.35:
        return {"ok": False, "reason": "5m_entry_impulse_chase", **details}
    if not directional:
        return {"ok": False, "reason": "5m_entry_lacks_directional_rejection", **details}
    if not (retest or reclaimed_level):
        return {"ok": False, "reason": "5m_entry_waiting_for_retest", **details}
    return {"ok": True, "reason": "confirmed_5m_retest_entry", **details}
