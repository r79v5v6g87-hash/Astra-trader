
import pandas as pd


def add_indicators(df):
    """Calculate technical indicators from OHLCV candles."""
    df = df.copy()

    required = ["open", "high", "low", "close", "volume"]
    if not all(col in df.columns for col in required):
        raise ValueError("OHLCV columns are missing")

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    # Moving averages
    for period in [9, 20, 50, 200]:
        df[f"ema_{period}"] = close.ewm(
            span=period, adjust=False
        ).mean()

    # RSI
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()
    avg_loss = loss.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, float("nan"))
    df["rsi"] = 100 - (100 / (1 + rs))
    df.loc[avg_loss == 0, "rsi"] = 100

    # MACD
    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()
    df["macd"] = fast - slow
    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    # ATR
    previous_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - previous_close).abs(),
        (low - previous_close).abs()
    ], axis=1).max(axis=1)

    df["atr"] = tr.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    # Bollinger Bands
    middle = close.rolling(20).mean()
    deviation = close.rolling(20).std()

    df["bb_middle"] = middle
    df["bb_upper"] = middle + 2 * deviation
    df["bb_lower"] = middle - 2 * deviation

    # Volume analysis
    df["volume_avg"] = volume.rolling(20).mean()

    # VWAP
    typical_price = (high + low + close) / 3
    cumulative_volume = volume.cumsum()

    df["vwap"] = (
        (typical_price * volume).cumsum()
        / cumulative_volume.replace(0, float("nan"))
    )

    # Previous support and resistance
    df["previous_high"] = high.shift(1).rolling(20).max()
    df["previous_low"] = low.shift(1).rolling(20).min()

    return df


def detect_smc(df):
    """Basic objective SMC-style pattern detection."""
    df = df.copy()

    # Fair Value Gaps
    df["bullish_fvg"] = (
        df["low"] > df["high"].shift(2)
    )

    df["bearish_fvg"] = (
        df["high"] < df["low"].shift(2)
    )

    # Liquidity sweeps
    previous_low = df["low"].shift(1).rolling(10).min()
    previous_high = df["high"].shift(1).rolling(10).max()

    df["bullish_sweep"] = (
        (df["low"] < previous_low)
        & (df["close"] > previous_low)
    )

    df["bearish_sweep"] = (
        (df["high"] > previous_high)
        & (df["close"] < previous_high)
    )

    # Break of recent structure
    df["bullish_bos"] = (
        df["close"] > df["previous_high"]
    )

    df["bearish_bos"] = (
        df["close"] < df["previous_low"]
    )

    return df


def analyze_market(df):
    """
    Analyze a market and return a demo signal.
    Input: DataFrame with open, high, low, close, volume.
    """

    if df is None or len(df) < 210:
        return {
            "signal": "WAIT",
            "score": 0,
            "reason": "Not enough candle data"
        }

    df = add_indicators(df)
    df = detect_smc(df)

    last = df.iloc[-1]

    values = [
        "ema_9", "ema_20", "ema_50", "ema_200",
        "rsi", "macd", "macd_signal", "atr",
        "vwap", "volume_avg", "previous_high",
        "previous_low"
    ]

    if last[values].isna().any():
        return {
            "signal": "WAIT",
            "score": 0,
            "reason": "Indicators are not ready"
        }

    if last["close"] <= 0 or last["atr"] <= 0:
        return {
            "signal": "WAIT",
            "score": 0,
            "reason": "Invalid market data"
        }

    buy = 0
    sell = 0
    reasons = []

    # EMA trend
    if last["ema_9"] > last["ema_20"] > last["ema_50"]:
        buy += 2
        reasons.append("Bullish EMA trend")

    elif last["ema_9"] < last["ema_20"] < last["ema_50"]:
        sell += 2
        reasons.append("Bearish EMA trend")

    # Long-term trend
    if last["close"] > last["ema_200"]:
        buy += 1
    elif last["close"] < last["ema_200"]:
        sell += 1

    # RSI
    if 50 < last["rsi"] < 70:
        buy += 1
        reasons.append("Bullish RSI")

    elif 30 < last["rsi"] < 50:
        sell += 1
        reasons.append("Bearish RSI")

    # MACD
    if last["macd"] > last["macd_signal"]:
        buy += 1
    elif last["macd"] < last["macd_signal"]:
        sell += 1

    # VWAP
    if last["close"] > last["vwap"]:
        buy += 1
    elif last["close"] < last["vwap"]:
        sell += 1

    # Volume confirmation
    if last["volume"] > last["volume_avg"]:
        if last["close"] > last["open"]:
            buy += 1
        elif last["close"] < last["open"]:
            sell += 1

    # Support and resistance breakout
    if last["bullish_bos"]:
        buy += 2
        reasons.append("Bullish structure breakout")

    if last["bearish_bos"]:
        sell += 2
        reasons.append("Bearish structure breakout")

    # Liquidity sweep
    if last["bullish_sweep"]:
        buy += 2
        reasons.append("Bullish liquidity sweep")

    if last["bearish_sweep"]:
        sell += 2
        reasons.append("Bearish liquidity sweep")

    # Fair Value Gap
    if last["bullish_fvg"]:
        buy += 1

    if last["bearish_fvg"]:
        sell += 1

    # Avoid conflicting signals
    if buy >= 6 and buy >= sell + 2:
        signal = "BUY"
        score = buy
        stop_loss = last["close"] - (1.5 * last["atr"])
        take_profit = last["close"] + (3 * last["atr"])

    elif sell >= 6 and sell >= buy + 2:
        signal = "SELL"
        score = sell
        stop_loss = last["close"] + (1.5 * last["atr"])
        take_profit = last["close"] - (3 * last["atr"])

    else:
        signal = "WAIT"
        score = max(buy, sell)
        stop_loss = None
        take_profit = None

    return {
        "signal": signal,
        "score": score,
        "buy_score": buy,
        "sell_score": sell,
        "price": float(last["close"]),
        "stop_loss": (
            float(stop_loss) if stop_loss is not None else None
        ),
        "take_profit": (
            float(take_profit) if take_profit is not None else None
        ),
        "reasons": reasons
    }
