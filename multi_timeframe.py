
import pandas as pd

from strategies import analyze_market


TIMEFRAMES = ["5m", "15m", "1h", "4h"]

MIN_TIMEFRAME_VOTES = 3
MIN_RISK_REWARD = 2.0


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
                "score": 0,
                "reason": "Not enough candle data"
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

        # Remove unfinished candle
        df = df.iloc[:-1].copy()

        if len(df) < 210:
            return {
                "timeframe": timeframe,
                "signal": "WAIT",
                "score": 0,
                "reason": "Not enough closed candles"
            }

        # Analyze market
        result = analyze_market(df)

        return {
            "timeframe": timeframe,
            "signal": result["signal"],
            "score": result["score"],
            "buy_score": result.get("buy_score", 0),
            "sell_score": result.get("sell_score", 0),
            "price": result.get("price"),
            "stop_loss": result.get("stop_loss"),
            "take_profit": result.get("take_profit"),
            "risk_reward": result.get("risk_reward"),
            "reasons": result.get("reasons", [])
        }

    except Exception as error:
        print(
            f"Timeframe error ({timeframe}): {error}"
        )

        return {
            "timeframe": timeframe,
            "signal": "WAIT",
            "score": 0,
            "reason": str(error)
        }


def analyze_all_timeframes(exchange, symbol):
    """
    Analyze 5m, 15m, 1h and 4h.
    Higher timeframes confirm market direction.
    """

    results = {}

    for timeframe in TIMEFRAMES:
        results[timeframe] = analyze_timeframe(
            exchange,
            symbol,
            timeframe
        )

    # Count signals
    buy_votes = sum(
        1 for item in results.values()
        if item["signal"] == "BUY"
    )

    sell_votes = sum(
        1 for item in results.values()
        if item["signal"] == "SELL"
    )

    buy_score = sum(
        item.get("score", 0)
        for item in results.values()
        if item["signal"] == "BUY"
    )

    sell_score = sum(
        item.get("score", 0)
        for item in results.values()
        if item["signal"] == "SELL"
    )

    # Higher timeframe confirmation
    higher_buy = (
        results["1h"]["signal"] == "BUY"
        and results["4h"]["signal"] == "BUY"
    )

    higher_sell = (
        results["1h"]["signal"] == "SELL"
        and results["4h"]["signal"] == "SELL"
    )

    final_signal = "WAIT"

    if higher_buy and buy_votes >= MIN_TIMEFRAME_VOTES:
        final_signal = "BUY"

    elif higher_sell and sell_votes >= MIN_TIMEFRAME_VOTES:
        final_signal = "SELL"

    # Select entry timeframe
    trade_plan = None

    if final_signal != "WAIT":

        for timeframe in ["5m", "15m"]:

            candidate = results[timeframe]

            if candidate["signal"] != final_signal:
                continue

            entry = candidate.get("price")
            stop_loss = candidate.get("stop_loss")
            take_profit = candidate.get("take_profit")
            risk_reward = candidate.get("risk_reward")

            if (
                entry is None
                or stop_loss is None
                or take_profit is None
                or risk_reward is None
            ):
                continue

            if risk_reward < MIN_RISK_REWARD:
                continue

            trade_plan = {
                "entry": entry,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "risk_reward": risk_reward,
                "entry_timeframe": timeframe
            }

            break

        # No valid entry plan
        if trade_plan is None:
            final_signal = "WAIT"

    return {
        "symbol": symbol,
        "signal": final_signal,

        "buy_votes": buy_votes,
        "sell_votes": sell_votes,

        "buy_score": buy_score,
        "sell_score": sell_score,

        "higher_timeframe_confirmation": (
            higher_buy if final_signal == "BUY"
            else higher_sell if final_signal == "SELL"
            else False
        ),

        "trade_plan": trade_plan,

        "min_risk_reward": MIN_RISK_REWARD,

        "timeframes": results
    }
