
import pandas as pd

from strategies import analyze_market


TIMEFRAMES = ["5m", "15m", "1h", "4h"]

MIN_TIMEFRAME_VOTES = 2
MIN_RISK_REWARD = 2.0


def wait_result(timeframe, reason):
    return {
        "timeframe": timeframe,
        "signal": "WAIT",
        "score": 0,
        "buy_score": 0,
        "sell_score": 0,
        "price": None,
        "stop_loss": None,
        "take_profit": None,
        "risk_reward": None,
        "reasons": [],
        "reason": str(reason)
    }


def analyze_timeframe(exchange, symbol, timeframe):
    """Analyze one closed-candle timeframe."""

    try:
        candles = exchange.fetch_ohlcv(
            symbol,
            timeframe=timeframe,
            limit=250
        )

        if not candles or len(candles) < 211:
            return wait_result(
                timeframe,
                "Not enough candle data"
            )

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

        numeric_columns = [
            "open", "high", "low", "close", "volume"
        ]

        for column in numeric_columns:
            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )

        df = df.dropna(
            subset=numeric_columns
        )

        # Remove unfinished candle
        if len(df) > 0:
            df = df.iloc[:-1].copy()

        if len(df) < 210:
            return wait_result(
                timeframe,
                "Not enough closed candles"
            )

        if (
            (df["close"] <= 0).any()
            or (df["volume"] < 0).any()
        ):
            return wait_result(
                timeframe,
                "Invalid OHLCV data"
            )

        result = analyze_market(df)

        if not isinstance(result, dict):
            return wait_result(
                timeframe,
                "Invalid analysis result"
            )

        signal = result.get("signal", "WAIT")

        if signal not in ["BUY", "SELL", "WAIT"]:
            return wait_result(
                timeframe,
                "Unknown trading signal"
            )

        return {
            "timeframe": timeframe,
            "signal": signal,
            "score": result.get("score", 0),
            "buy_score": result.get("buy_score", 0),
            "sell_score": result.get("sell_score", 0),
            "price": result.get("price"),
            "stop_loss": result.get("stop_loss"),
            "take_profit": result.get("take_profit"),
            "risk_reward": result.get("risk_reward"),
            "reasons": result.get("reasons", []),
            "reason": result.get("reason")
        }

    except Exception as error:
        print(
            f"Timeframe error ({symbol}, {timeframe}): {error}"
        )

        return wait_result(timeframe, error)


def analyze_all_timeframes(exchange, symbol):
    """Top-down framework: 4h/1h context, 15m setup, 5m entry trigger."""
    results = {
        timeframe: analyze_timeframe(exchange, symbol, timeframe)
        for timeframe in TIMEFRAMES
    }

    buy_votes = sum(item["signal"] == "BUY" for item in results.values())
    sell_votes = sum(item["signal"] == "SELL" for item in results.values())
    buy_score = sum(item.get("score", 0) for item in results.values() if item["signal"] == "BUY")
    sell_score = sum(item.get("score", 0) for item in results.values() if item["signal"] == "SELL")

    setup = results["15m"]
    trigger = results["5m"]
    side = setup["signal"]
    opposite = "SELL" if side == "BUY" else "BUY"
    higher = (results["1h"]["signal"], results["4h"]["signal"])
    opposing_higher = sum(value == opposite for value in higher)

    final_signal = "WAIT"
    trade_plan = None

    # 15m defines the setup and 5m must confirm the actual entry.
    # 1h/4h add context; neither one can veto a setup by itself.
    if (
        side in ("BUY", "SELL")
        and trigger["signal"] == side
        and int(setup.get("score", 0) or 0) >= 5
        and int(trigger.get("score", 0) or 0) >= 3
        and int(setup.get("score", 0) or 0) + int(trigger.get("score", 0) or 0) >= 7
    ):
        # A reversal against both higher timeframes must be exceptional.
        if opposing_higher < 2 or (
            int(setup.get("score", 0) or 0) >= 8
            and int(trigger.get("score", 0) or 0) >= 4
            and int(setup.get("score", 0) or 0) + int(trigger.get("score", 0) or 0) >= 12
            and any(
                term in " ".join(setup.get("reasons", [])).lower()
                for term in ("change of character", "liquidity sweep", "order block")
            )
        ):
            final_signal = side

    # Prefer the 5m trigger's plan; use the 15m setup plan only if 5m
    # has no valid structural stop/target, while keeping direction aligned.
    if final_signal != "WAIT":
        for timeframe in ("5m", "15m"):
            candidate = results[timeframe]
            if candidate["signal"] != final_signal:
                continue
            entry = candidate.get("price")
            stop_loss = candidate.get("stop_loss")
            take_profit = candidate.get("take_profit")
            if any(value is None for value in (entry, stop_loss, take_profit)):
                continue
            try:
                entry, stop_loss, take_profit = map(float, (entry, stop_loss, take_profit))
            except (TypeError, ValueError):
                continue

            risk = entry - stop_loss if final_signal == "BUY" else stop_loss - entry
            reward = take_profit - entry if final_signal == "BUY" else entry - take_profit
            if risk <= 0 or reward <= 0:
                continue
            risk_reward = reward / risk
            if risk_reward < MIN_RISK_REWARD:
                continue

            trade_plan = {
                "entry": entry,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "risk": risk,
                "reward": reward,
                "risk_reward": round(risk_reward, 2),
                "entry_timeframe": timeframe
            }
            break

        if trade_plan is None:
            final_signal = "WAIT"

    higher_support = sum(value == final_signal for value in higher) if final_signal != "WAIT" else 0
    return {
        "symbol": symbol,
        "signal": final_signal,
        "buy_votes": int(buy_votes),
        "sell_votes": int(sell_votes),
        "buy_score": buy_score,
        "sell_score": sell_score,
        "higher_timeframe_confirmation": higher_support > 0,
        "higher_timeframe_support": int(higher_support),
        "higher_timeframe_conflicts": int(opposing_higher if final_signal != "WAIT" else 0),
        "trade_plan": trade_plan,
        "min_risk_reward": MIN_RISK_REWARD,
        "timeframes": results
    }
