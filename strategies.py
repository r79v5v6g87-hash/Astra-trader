
import pandas as pd
import numpy as np


# =========================================================
# ASTRA TRADER AI - PROFESSIONAL STRATEGY ENGINE
# DEMO / PAPER ANALYSIS ONLY
# =========================================================

MIN_CANDLES = 210
PIVOT_LEFT = 3
PIVOT_RIGHT = 3
ATR_PERIOD = 14
MAX_LEVELS = 150


def empty_result(reason):
    return {
        "signal": "WAIT",
        "score": 0,
        "buy_score": 0,
        "sell_score": 0,
        "price": None,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
        "tp1": None,
        "tp2": None,
        "tp3": None,
        "tp4": None,
        "maximum_potential": None,
        "risk": None,
        "reward": None,
        "risk_reward": None,
        "tp1_rr": None,
        "tp2_rr": None,
        "tp3_rr": None,
        "tp4_rr": None,
        "maximum_rr": None,
        "confidence": 0,
        "reasons": [],
        "warnings": [reason],
        "market_structure": "UNKNOWN",
        "trend": "NEUTRAL",
        "bullish_fvg": False,
        "bearish_fvg": False,
        "bullish_sweep": False,
        "bearish_sweep": False,
        "bullish_bos": False,
        "bearish_bos": False,
        "bullish_choch": False,
        "bearish_choch": False,
        "bullish_order_block": False,
        "bearish_order_block": False,
        "targets": [],
    }


# =========================================================
# DATA VALIDATION
# =========================================================

def prepare_data(df):
    if df is None or not isinstance(df, pd.DataFrame):
        raise ValueError("Invalid candle dataframe")

    required = ["open", "high", "low", "close", "volume"]

    if not all(column in df.columns for column in required):
        raise ValueError("OHLCV columns are missing")

    data = df.copy()

    for column in required:
        data[column] = pd.to_numeric(
            data[column], errors="coerce"
        )

    data = data.replace(
        [np.inf, -np.inf], np.nan
    ).dropna(subset=required)

    data = data.reset_index(drop=True)

    if len(data) < MIN_CANDLES:
        raise ValueError("Not enough valid candles")

    if (
        (data["close"] <= 0).any()
        or (data["high"] < data["low"]).any()
        or (data["volume"] < 0).any()
    ):
        raise ValueError("Invalid OHLCV values")

    return data


# =========================================================
# TECHNICAL INDICATORS
# =========================================================

def add_indicators(df):
    df = df.copy()

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    # EMA
    for period in [9, 20, 50, 100, 200]:
        df[f"ema_{period}"] = close.ewm(
            span=period,
            adjust=False
        ).mean()

    # RSI
    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    df["rsi"] = 100 - (100 / (1 + rs))

    df.loc[
        (avg_loss == 0) & (avg_gain > 0),
        "rsi"
    ] = 100

    df.loc[
        (avg_gain == 0) & (avg_loss > 0),
        "rsi"
    ] = 0

    df.loc[
        (avg_gain == 0) & (avg_loss == 0),
        "rsi"
    ] = 50

    # MACD
    fast = close.ewm(
        span=12, adjust=False
    ).mean()

    slow = close.ewm(
        span=26, adjust=False
    ).mean()

    df["macd"] = fast - slow

    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()

    df["macd_hist"] = (
        df["macd"] - df["macd_signal"]
    )

    # ATR
    previous_close = close.shift(1)

    tr = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    df["atr"] = tr.ewm(
        alpha=1 / ATR_PERIOD,
        adjust=False,
        min_periods=ATR_PERIOD
    ).mean()

    # Bollinger Bands
    middle = close.rolling(20).mean()
    deviation = close.rolling(20).std()

    df["bb_middle"] = middle
    df["bb_upper"] = middle + 2 * deviation
    df["bb_lower"] = middle - 2 * deviation

    # Volume
    df["volume_avg"] = volume.rolling(20).mean()

    df["volume_ratio"] = (
        volume / df["volume_avg"].replace(0, np.nan)
    )

    # Rolling VWAP
    typical_price = (high + low + close) / 3

    price_volume = typical_price * volume

    df["vwap"] = (
        price_volume.rolling(100).sum()
        / volume.rolling(100).sum().replace(0, np.nan)
    )

    # Previous support / resistance
    df["previous_high"] = (
        high.shift(1).rolling(20).max()
    )

    df["previous_low"] = (
        low.shift(1).rolling(20).min()
    )

    # Candle strength
    candle_range = (high - low).replace(0, np.nan)

    df["body_ratio"] = (
        (close - df["open"]).abs() / candle_range
    )

    df["close_position"] = (
        (close - low) / candle_range
    )

    return df


# =========================================================
# MARKET STRUCTURE - CONFIRMED PIVOTS
# =========================================================

def detect_market_structure(df):
    df = df.copy()

    window = PIVOT_LEFT + PIVOT_RIGHT + 1

    rolling_high = df["high"].rolling(
        window,
        center=True
    ).max()

    rolling_low = df["low"].rolling(
        window,
        center=True
    ).min()

    # A pivot becomes available only after
    # PIVOT_RIGHT candles have closed.

    pivot_high = (
        df["high"].eq(rolling_high)
    )

    pivot_low = (
        df["low"].eq(rolling_low)
    )

    df["confirmed_swing_high"] = (
        df["high"].where(pivot_high).shift(PIVOT_RIGHT)
    )

    df["confirmed_swing_low"] = (
        df["low"].where(pivot_low).shift(PIVOT_RIGHT)
    )

    df["swing_high"] = (
        df["confirmed_swing_high"].ffill()
    )

    df["swing_low"] = (
        df["confirmed_swing_low"].ffill()
    )

    previous_high = df["swing_high"].shift(1)
    previous_low = df["swing_low"].shift(1)

    previous_close = df["close"].shift(1)

    # Break of Structure
    df["bullish_bos"] = (
        (df["close"] > previous_high)
        & (previous_close <= previous_high)
        & previous_high.notna()
    )

    df["bearish_bos"] = (
        (df["close"] < previous_low)
        & (previous_close >= previous_low)
        & previous_low.notna()
    )

    # Trend context
    df["trend_up"] = (
        (df["ema_50"] > df["ema_200"])
        & (df["close"] > df["ema_50"])
    )

    df["trend_down"] = (
        (df["ema_50"] < df["ema_200"])
        & (df["close"] < df["ema_50"])
    )

    # CHoCH: opposite structural break
    df["bullish_choch"] = (
        df["bullish_bos"] & df["trend_down"].shift(1).fillna(False)
    )

    df["bearish_choch"] = (
        df["bearish_bos"] & df["trend_up"].shift(1).fillna(False)
    )

    return df


# =========================================================
# SMART MONEY CONCEPTS
# =========================================================

def detect_smc(df):
    """Detect confirmed SMC events; avoid scoring untouched or already-invalidated zones."""
    df = df.copy()
    size = len(df)

    # Candle displacement is measured relative to both candle body and
    # recent traded volume. It is used to qualify gaps and BOS events.
    bullish_displacement = (
        (df["close"] > df["open"])
        & (df["body_ratio"] >= 0.55)
        & (df["volume_ratio"] >= 1.0)
    )
    bearish_displacement = (
        (df["close"] < df["open"])
        & (df["body_ratio"] >= 0.55)
        & (df["volume_ratio"] >= 1.0)
    )
    df["bullish_displacement"] = bullish_displacement.fillna(False)
    df["bearish_displacement"] = bearish_displacement.fillna(False)

    # Raw three-candle FVGs are valid only when the middle candle shows
    # directional displacement and the gap is material relative to ATR.
    gap_min = (df["atr"].fillna(0) * 0.08).clip(lower=1e-12)
    bull_gap = df["low"] - df["high"].shift(2)
    bear_gap = df["low"].shift(2) - df["high"]
    raw_bull_fvg = (
        (bull_gap >= gap_min)
        & df["bullish_displacement"].shift(1).fillna(False)
    )
    raw_bear_fvg = (
        (bear_gap >= gap_min)
        & df["bearish_displacement"].shift(1).fillna(False)
    )

    df["bullish_fvg"] = False
    df["bearish_fvg"] = False
    df["bullish_fvg_low"] = np.nan
    df["bullish_fvg_high"] = np.nan
    df["bearish_fvg_low"] = np.nan
    df["bearish_fvg_high"] = np.nan

    # A gap contributes only on a later, directional retest while it
    # remains unfilled. This prevents a newly-created gap from being
    # mistaken for an entry confirmation.
    for i in range(3, size):
        for j in range(max(0, i - 30), i):
            if bool(raw_bull_fvg.iloc[j]):
                zone_low = float(df.at[j - 2, "high"])
                zone_high = float(df.at[j, "low"])
                later = df.iloc[j + 1:i + 1]
                invalidated = bool((later["close"] < zone_low).any())
                touched = (
                    float(df.at[i, "low"]) <= zone_high
                    and float(df.at[i, "high"]) >= zone_low
                )
                midpoint = (zone_low + zone_high) / 2.0
                if (not invalidated and touched
                        and float(df.at[i, "close"]) > midpoint
                        and float(df.at[i, "close"]) > float(df.at[i, "open"])):
                    df.at[i, "bullish_fvg"] = True
                    df.at[i, "bullish_fvg_low"] = zone_low
                    df.at[i, "bullish_fvg_high"] = zone_high
                    break

            if bool(raw_bear_fvg.iloc[j]):
                zone_low = float(df.at[j, "high"])
                zone_high = float(df.at[j - 2, "low"])
                later = df.iloc[j + 1:i + 1]
                invalidated = bool((later["close"] > zone_high).any())
                touched = (
                    float(df.at[i, "high"]) >= zone_low
                    and float(df.at[i, "low"]) <= zone_high
                )
                midpoint = (zone_low + zone_high) / 2.0
                if (not invalidated and touched
                        and float(df.at[i, "close"]) < midpoint
                        and float(df.at[i, "close"]) < float(df.at[i, "open"])):
                    df.at[i, "bearish_fvg"] = True
                    df.at[i, "bearish_fvg_low"] = zone_low
                    df.at[i, "bearish_fvg_high"] = zone_high
                    break

    # Liquidity sweep: first identify a stop run, then wait for a later
    # displacement candle to break the sweep candle's opposite extreme.
    old_low = df["low"].shift(1).rolling(10).min()
    old_high = df["high"].shift(1).rolling(10).max()
    raw_bull_sweep = (
        (df["low"] < old_low)
        & (df["close"] > old_low)
        & (df["close_position"] >= 0.55)
    ).fillna(False)
    raw_bear_sweep = (
        (df["high"] > old_high)
        & (df["close"] < old_high)
        & (df["close_position"] <= 0.45)
    ).fillna(False)

    df["bullish_sweep"] = False
    df["bearish_sweep"] = False
    for i in range(1, size):
        for j in range(max(0, i - 3), i):
            if (bool(raw_bull_sweep.iloc[j])
                    and bool(df.at[i, "bullish_displacement"])
                    and float(df.at[i, "close"]) > float(df.at[j, "high"])):
                df.at[i, "bullish_sweep"] = True
                break
            if (bool(raw_bear_sweep.iloc[j])
                    and bool(df.at[i, "bearish_displacement"])
                    and float(df.at[i, "close"]) < float(df.at[j, "low"])):
                df.at[i, "bearish_sweep"] = True
                break

    # Equal highs/lows are common resting-liquidity pools. Only count a
    # sweep when price trades through a repeated level and closes back
    # across it; this avoids treating a simple touch as a liquidity grab.
    df["bullish_equal_low_sweep"] = False
    df["bearish_equal_high_sweep"] = False
    for i in range(20, size):
        atr_now = float(df.at[i, "atr"])
        price_now = float(df.at[i, "close"])
        if not np.isfinite(atr_now) or atr_now <= 0 or price_now <= 0:
            continue
        tolerance = max(atr_now * 0.12, price_now * 0.0005)
        prior = df.iloc[i - 20:i]

        def repeated_level(values):
            ordered = sorted(float(value) for value in values)
            clusters = []
            for value in ordered:
                if not clusters or value - clusters[-1][-1] > tolerance:
                    clusters.append([value])
                else:
                    clusters[-1].append(value)
            valid = [cluster for cluster in clusters if len(cluster) >= 2]
            if not valid:
                return None
            strongest = max(valid, key=lambda cluster: (len(cluster), -abs(sum(cluster) / len(cluster) - price_now)))
            return sum(strongest) / len(strongest)

        low_pool = repeated_level(prior["low"].tolist())
        high_pool = repeated_level(prior["high"].tolist())
        if low_pool is not None:
            if (float(df.at[i, "low"]) < low_pool
                    and price_now > low_pool
                    and float(df.at[i, "close_position"]) >= 0.55):
                df.at[i, "bullish_equal_low_sweep"] = True
        if high_pool is not None:
            if (float(df.at[i, "high"]) > high_pool
                    and price_now < high_pool
                    and float(df.at[i, "close_position"]) <= 0.45):
                df.at[i, "bearish_equal_high_sweep"] = True

    # Order blocks are created by a BOS with displacement. They score
    # only after a later retest and directional reaction, provided price
    # has not closed through the invalidation side of the zone.
    df["bullish_order_block"] = False
    df["bearish_order_block"] = False
    df["bullish_ob_low"] = np.nan
    df["bullish_ob_high"] = np.nan
    df["bearish_ob_low"] = np.nan
    df["bearish_ob_high"] = np.nan

    bull_ob_events = []
    bear_ob_events = []
    for i in range(12, size):
        if bool(df.at[i, "bullish_bos"]) and bool(df.at[i, "bullish_displacement"]):
            for j in range(i - 1, max(-1, i - 13), -1):
                if float(df.at[j, "close"]) < float(df.at[j, "open"]):
                    bull_ob_events.append((i, j, float(df.at[j, "low"]), float(df.at[j, "high"])))
                    break
        if bool(df.at[i, "bearish_bos"]) and bool(df.at[i, "bearish_displacement"]):
            for j in range(i - 1, max(-1, i - 13), -1):
                if float(df.at[j, "close"]) > float(df.at[j, "open"]):
                    bear_ob_events.append((i, j, float(df.at[j, "low"]), float(df.at[j, "high"])))
                    break

    for i in range(size):
        for event_i, candle_i, zone_low, zone_high in reversed(bull_ob_events):
            if event_i >= i or i - event_i > 40:
                continue
            later = df.iloc[event_i + 1:i + 1]
            if bool((later["close"] < zone_low).any()):
                continue
            touched = float(df.at[i, "low"]) <= zone_high and float(df.at[i, "high"]) >= zone_low
            if touched and float(df.at[i, "close"]) > (zone_low + zone_high) / 2 and float(df.at[i, "close"]) > float(df.at[i, "open"]):
                df.at[i, "bullish_order_block"] = True
                df.at[i, "bullish_ob_low"] = zone_low
                df.at[i, "bullish_ob_high"] = zone_high
                break

        for event_i, candle_i, zone_low, zone_high in reversed(bear_ob_events):
            if event_i >= i or i - event_i > 40:
                continue
            later = df.iloc[event_i + 1:i + 1]
            if bool((later["close"] > zone_high).any()):
                continue
            touched = float(df.at[i, "high"]) >= zone_low and float(df.at[i, "low"]) <= zone_high
            if touched and float(df.at[i, "close"]) < (zone_low + zone_high) / 2 and float(df.at[i, "close"]) < float(df.at[i, "open"]):
                df.at[i, "bearish_order_block"] = True
                df.at[i, "bearish_ob_low"] = zone_low
                df.at[i, "bearish_ob_high"] = zone_high
                break

    return df


# =========================================================
# TARGET CALCULATION
# =========================================================

def get_targets(df, direction, entry, stop_loss, atr):
    risk = abs(entry - stop_loss)

    if risk <= 0 or atr <= 0:
        return []

    if direction == "BUY":
        raw_levels = (
            df["confirmed_swing_high"]
            .dropna()
            .tail(MAX_LEVELS)
            .tolist()
        )

        levels = sorted(set(
            float(x) for x in raw_levels
            if x > entry * 1.001
        ))

        # If no real resistance is available,
        # use conservative ATR projections.
        fallback = [
            entry + atr * x
            for x in [1.5, 2.5, 4.0, 6.0]
        ]

    else:
        raw_levels = (
            df["confirmed_swing_low"]
            .dropna()
            .tail(MAX_LEVELS)
            .tolist()
        )

        levels = sorted(set(
            float(x) for x in raw_levels
            if x < entry * 0.999
        ), reverse=True)

        fallback = [
            entry - atr * x
            for x in [1.5, 2.5, 4.0, 6.0]
        ]

    # Use actual market levels first.
    # ATR projections are used only when needed.
    targets = levels[:4]

    for target in fallback:
        if len(targets) >= 4:
            break

        if direction == "BUY":
            if target > entry and all(
                abs(target - x) / entry > 0.002
                for x in targets
            ):
                targets.append(target)
        else:
            if target < entry and all(
                abs(target - x) / entry > 0.002
                for x in targets
            ):
                targets.append(target)

    targets = sorted(
        targets,
        reverse=(direction == "SELL")
    )

    result = []

    for index, target in enumerate(targets[:4], start=1):
        reward = (
            target - entry
            if direction == "BUY"
            else entry - target
        )

        rr = reward / risk

        result.append({
            "name": f"TP{index}",
            "price": float(target),
            "risk_reward": round(float(rr), 2),
            "type": (
                "STRUCTURE"
                if target in levels
                else "ATR_PROJECTION"
            )
        })

    return result


# =========================================================
# MAIN MARKET ANALYSIS
# =========================================================

def analyze_market(df):
    try:
        df = prepare_data(df)
        df = add_indicators(df)
        df = detect_market_structure(df)
        df = detect_smc(df)

    except (ValueError, TypeError, KeyError) as error:
        return empty_result(str(error))

    last = df.iloc[-1]
    previous = df.iloc[-2]

    required = [
        "ema_9", "ema_20", "ema_50", "ema_200",
        "rsi", "macd", "macd_signal", "atr",
        "vwap", "volume_avg", "swing_high", "swing_low"
    ]

    if last[required].isna().any():
        return empty_result("Indicators are not ready")

    entry = float(last["close"])
    atr = float(last["atr"])

    if entry <= 0 or atr <= 0:
        return empty_result("Invalid price or ATR")

    buy = 0
    sell = 0
    reasons = []
    warnings = []

    # -----------------------------------------------------
    # INDICATORS: CONTEXT ONLY, NEVER SIGNAL VOTES
    # -----------------------------------------------------
    if last["rsi"] >= 75:
        warnings.append("RSI is overbought; avoid chasing")
    elif last["rsi"] <= 25:
        warnings.append("RSI is oversold; avoid chasing")

    if last["volume_ratio"] >= 1.3:
        reasons.append("Volume expansion confirms the candle")
    if entry > last["ema_200"]:
        reasons.append("Price is above EMA200 (context only)")
    elif entry < last["ema_200"]:
        reasons.append("Price is below EMA200 (context only)")

    # -----------------------------------------------------
    # 6. MARKET STRUCTURE
    # -----------------------------------------------------

    if last["bullish_bos"]:
        buy += 3
        reasons.append("Bullish Break of Structure")

    if last["bearish_bos"]:
        sell += 3
        reasons.append("Bearish Break of Structure")

    if last["bullish_choch"]:
        buy += 2
        reasons.append("Bullish Change of Character")

    if last["bearish_choch"]:
        sell += 2
        reasons.append("Bearish Change of Character")

    # -----------------------------------------------------
    # 7. LIQUIDITY
    # -----------------------------------------------------

    if last["bullish_sweep"]:
        buy += 2
        reasons.append("Bullish liquidity sweep")

    if last["bearish_sweep"]:
        sell += 2
        reasons.append("Bearish liquidity sweep")
    if last.get("bullish_equal_low_sweep", False):
        buy += 2
        reasons.append("Bullish equal-low liquidity sweep")
    if last.get("bearish_equal_high_sweep", False):
        sell += 2
        reasons.append("Bearish equal-high liquidity sweep")

    # -----------------------------------------------------
    # 8. FAIR VALUE GAP
    # -----------------------------------------------------

    if last["bullish_fvg"]:
        buy += 1
        reasons.append("Bullish Fair Value Gap")

    if last["bearish_fvg"]:
        sell += 1
        reasons.append("Bearish Fair Value Gap")

    # -----------------------------------------------------
    # 9. ORDER BLOCK
    # -----------------------------------------------------

    if last["bullish_order_block"]:
        buy += 3
        reasons.append("Bullish Order Block")

    if last["bearish_order_block"]:
        sell += 3
        reasons.append("Bearish Order Block")

    # Price-action confirmation: engulfing and rejection candles.
    prev_bear = previous["close"] < previous["open"]
    prev_bull = previous["close"] > previous["open"]
    curr_bull = last["close"] > last["open"]
    curr_bear = last["close"] < last["open"]
    bullish_engulf = curr_bull and prev_bear and last["close"] >= previous["open"] and last["open"] <= previous["close"]
    bearish_engulf = curr_bear and prev_bull and last["close"] <= previous["open"] and last["open"] >= previous["close"]

    candle_range = max(float(last["high"] - last["low"]), 1e-12)
    body = abs(float(last["close"] - last["open"]))
    lower_wick = min(float(last["open"]), float(last["close"])) - float(last["low"])
    upper_wick = float(last["high"]) - max(float(last["open"]), float(last["close"]))
    bullish_rejection = lower_wick >= max(body * 1.5, atr * 0.15) and float(last["close_position"]) >= 0.65
    bearish_rejection = upper_wick >= max(body * 1.5, atr * 0.15) and float(last["close_position"]) <= 0.35

    # Strong close-location + range expansion identifies real displacement
    # breakouts; an inside-bar break adds a separate continuation trigger.
    body_ratio = body / candle_range
    bullish_momentum = (
        curr_bull and body_ratio >= 0.65
        and float(last["close_position"]) >= 0.80
        and candle_range >= atr * 1.05
    )
    bearish_momentum = (
        curr_bear and body_ratio >= 0.65
        and float(last["close_position"]) <= 0.20
        and candle_range >= atr * 1.05
    )
    two_back = df.iloc[-3]
    inside_previous = (
        float(previous["high"]) <= float(two_back["high"])
        and float(previous["low"]) >= float(two_back["low"])
    )
    bullish_inside_break = (
        inside_previous and curr_bull
        and float(last["close"]) > float(previous["high"])
        and float(last["close_position"]) >= 0.70
    )
    bearish_inside_break = (
        inside_previous and curr_bear
        and float(last["close"]) < float(previous["low"])
        and float(last["close_position"]) <= 0.30
    )

    if bullish_engulf:
        buy += 2
        reasons.append("Bullish engulfing price action")
    if bearish_engulf:
        sell += 2
        reasons.append("Bearish engulfing price action")
    if bullish_rejection:
        buy += 2
        reasons.append("Bullish rejection candle")
    if bearish_rejection:
        sell += 2
        reasons.append("Bearish rejection candle")
    if bullish_momentum:
        buy += 2
        reasons.append("Bullish momentum breakout price action")
    if bearish_momentum:
        sell += 2
        reasons.append("Bearish momentum breakout price action")
    if bullish_inside_break:
        buy += 2
        reasons.append("Bullish inside-bar breakout price action")
    if bearish_inside_break:
        sell += 2
        reasons.append("Bearish inside-bar breakout price action")

    # Displacement is a price-action confirmation, not an indicator vote.
    if last["bullish_displacement"]:
        buy += 1
        reasons.append("Bullish displacement")
    if last["bearish_displacement"]:
        sell += 1
        reasons.append("Bearish displacement")

    # -----------------------------------------------------
    # SIGNAL DECISION: STRUCTURE / SMC / PRICE ACTION LEAD
    # Slightly more responsive threshold: still requires a clear directional edge, not indicator-only votes.
    # -----------------------------------------------------

    signal = "WAIT"

    if buy >= 4 and buy >= sell + 1:
        signal = "BUY"

    elif sell >= 4 and sell >= buy + 1:
        signal = "SELL"

    score = max(buy, sell)

    if signal == "WAIT":
        return {
            **empty_result("No sufficiently confirmed trading setup"),
            "price": entry,
            "score": score,
            "buy_score": buy,
            "sell_score": sell,
            "reasons": reasons,
            "warnings": warnings,
            "trend": (
                "BULLISH" if buy > sell
                else "BEARISH" if sell > buy
                else "NEUTRAL"
            ),
            "market_structure": "NO_CONFIRMED_BREAK",
            "bullish_fvg": bool(last["bullish_fvg"]),
            "bearish_fvg": bool(last["bearish_fvg"]),
            "bullish_sweep": bool(last["bullish_sweep"]),
            "bearish_sweep": bool(last["bearish_sweep"]),
            "bullish_bos": bool(last["bullish_bos"]),
            "bearish_bos": bool(last["bearish_bos"]),
            "bullish_choch": bool(last["bullish_choch"]),
            "bearish_choch": bool(last["bearish_choch"]),
            "bullish_order_block": bool(last["bullish_order_block"]),
            "bearish_order_block": bool(last["bearish_order_block"]),
        }

    # -----------------------------------------------------
    # STOP LOSS
    # -----------------------------------------------------

    if signal == "BUY":
        structural_stop = float(last["swing_low"])

        stop_loss = (
            structural_stop - atr * 0.25
            if structural_stop < entry
            else entry - atr * 1.5
        )

        if entry - stop_loss > atr * 3:
            stop_loss = entry - atr * 1.5

    else:
        structural_stop = float(last["swing_high"])

        stop_loss = (
            structural_stop + atr * 0.25
            if structural_stop > entry
            else entry + atr * 1.5
        )

        if stop_loss - entry > atr * 3:
            stop_loss = entry + atr * 1.5

    risk = abs(entry - stop_loss)

    if risk <= 0:
        return empty_result("Invalid stop loss")

    # -----------------------------------------------------
    # TAKE PROFIT TARGETS
    # -----------------------------------------------------

    targets = get_targets(
        df,
        signal,
        entry,
        stop_loss,
        atr
    )

    if not targets:
        return empty_result("Unable to calculate targets")

    target_prices = [
        item["price"] for item in targets
    ]

    tp1 = target_prices[0] if len(target_prices) > 0 else None
    tp2 = target_prices[1] if len(target_prices) > 1 else None
    tp3 = target_prices[2] if len(target_prices) > 2 else None
    tp4 = target_prices[3] if len(target_prices) > 3 else None

    maximum_potential = target_prices[-1]

    reward = abs(tp1 - entry)

    risk_reward = reward / risk

    # -----------------------------------------------------
    # CONFIDENCE - INTERNAL SCORE, NOT WIN PROBABILITY
    # -----------------------------------------------------

    confidence = min(
        95,
        round(
            (score / 18) * 100
        )
    )

    if buy > 0 and sell > 0:
        conflict = min(buy, sell) / max(buy, sell)

        if conflict > 0.70:
            warnings.append(
                "Strong opposing market evidence"
            )
            confidence = max(0, confidence - 15)

    # -----------------------------------------------------
    # FINAL RESULT
    # -----------------------------------------------------

    return {
        "signal": signal,
        "score": score,
        "buy_score": buy,
        "sell_score": sell,

        "price": entry,
        "entry": entry,

        "stop_loss": float(stop_loss),
        "take_profit": float(tp1),

        "tp1": float(tp1) if tp1 is not None else None,
        "tp2": float(tp2) if tp2 is not None else None,
        "tp3": float(tp3) if tp3 is not None else None,
        "tp4": float(tp4) if tp4 is not None else None,

        "maximum_potential": float(maximum_potential),

        "risk": float(risk),
        "reward": float(reward),
        "risk_reward": round(float(risk_reward), 2),

        "tp1_rr": targets[0]["risk_reward"] if len(targets) > 0 else None,
        "tp2_rr": targets[1]["risk_reward"] if len(targets) > 1 else None,
        "tp3_rr": targets[2]["risk_reward"] if len(targets) > 2 else None,
        "tp4_rr": targets[3]["risk_reward"] if len(targets) > 3 else None,

        "maximum_rr": targets[-1]["risk_reward"],

        "confidence": confidence,
        "reasons": reasons,
        "warnings": warnings,

        "market_structure": (
            "BULLISH" if signal == "BUY" else "BEARISH"
        ),

        "trend": (
            "BULLISH" if last["trend_up"]
            else "BEARISH" if last["trend_down"]
            else "NEUTRAL"
        ),

        "bullish_fvg": bool(last["bullish_fvg"]),
        "bearish_fvg": bool(last["bearish_fvg"]),

        "bullish_sweep": bool(last["bullish_sweep"]),
        "bearish_sweep": bool(last["bearish_sweep"]),

        "bullish_bos": bool(last["bullish_bos"]),
        "bearish_bos": bool(last["bearish_bos"]),

        "bullish_choch": bool(last["bullish_choch"]),
        "bearish_choch": bool(last["bearish_choch"]),

        "bullish_order_block": bool(last["bullish_order_block"]),
        "bearish_order_block": bool(last["bearish_order_block"]),

        "targets": targets,
    }
