
import pandas as pd
from strategies import analyze_market


TIMEFRAMES = ["5m", "15m", "1h", "4h"]


def analyze_timeframe(exchange, symbol, timeframe):
    """Analyze one timeframe using public WEEX market data."""

    try:
        candles = exchange.fetch_ohlcv(
            symbol,
            timeframe=timeframe,
            limit=250
        )

        if not candles or len(candles) < 211:
            return {
                "timeframe": timeframe,
                "signal": "WAIT",
                "score": 0
            }

        df = pd.DataFrame(
            candles,
            columns=[
                "timestamp",
                "open",
                "high",
                "low",
                "close",
                "volume"
            ]
        )

        # Ignore unfinished candle
        df = df.iloc[:-1].copy()

        result = analyze_market(df)

        return {
            "timeframe": timeframe,
            "signal": result["signal"],
            "score": result["score"],
            "price": result.get("price")
        }

    except Exception as error:
        print("Timeframe error:", timeframe, error)

        return {
            "timeframe": timeframe,
            "signal": "WAIT",
            "score": 0
        }


def analyze_all_timeframes(exchange, symbol):
    """Compare 5m, 15m, 1h and 4h signals."""

    results = {}

    for timeframe in TIMEFRAMES:
        results[timeframe] = analyze_timeframe(
            exchange,
            symbol,
            timeframe
        )

    buy_votes = sum(
        1 for item in results.values()
        if item["signal"] == "BUY"
    )

    sell_votes = sum(
        1 for item in results.values()
        if item["signal"] == "SELL"
    )

    # Higher timeframe agreement
    if (
        results["1h"]["signal"] == "BUY"
        and results["4h"]["signal"] == "BUY"
        and buy_votes >= 3
    ):
        final_signal = "BUY"

    elif (
        results["1h"]["signal"] == "SELL"
        and results["4h"]["signal"] == "SELL"
        and sell_votes >= 3
    ):
        final_signal = "SELL"

    else:
        final_signal = "WAIT"

    return {
        "symbol": symbol,
        "signal": final_signal,
        "buy_votes": buy_votes,
        "sell_votes": sell_votes,
        "timeframes": results
    }
