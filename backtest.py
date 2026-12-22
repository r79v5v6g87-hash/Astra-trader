
import pandas as pd
from strategies import analyze_market


def run_backtest(
    df,
    initial_capital=20,
    risk_percent=0.01,
    fee_rate=0.001,
    max_holding_candles=30
):
    """
    Historical demo backtest.
    Uses the previous candle's signal and enters
    at the next candle's open.
    """

    if df is None or len(df) < 211:
        raise ValueError("At least 211 candles are required")

    required = ["open", "high", "low", "close", "volume"]

    if not all(col in df.columns for col in required):
        raise ValueError("Missing OHLCV columns")

    if initial_capital <= 0:
        raise ValueError("Capital must be positive")

    capital = float(initial_capital)
    trades = []
    i = 210

    while i < len(df):
        # Analyze only candles available before entry
        history = df.iloc[:i].copy()
        signal = analyze_market(history)

        if signal["signal"] not in ["BUY", "SELL"]:
            i += 1
            continue

        entry = float(df.iloc[i]["open"])
        stop = float(signal["stop_loss"])
        target = float(signal["take_profit"])

        if entry <= 0:
            i += 1
            continue

        is_long = signal["signal"] == "BUY"

        # Ensure stop and target are on correct sides
        if is_long:
            if not stop < entry < target:
                i += 1
                continue
        else:
            if not target < entry < stop:
                i += 1
                continue

        risk_per_unit = abs(entry - stop)
        risk_amount = capital * risk_percent
        quantity = risk_amount / risk_per_unit

        exit_price = None
        exit_reason = "TIME"
        exit_index = min(
            i + max_holding_candles - 1,
            len(df) - 1
        )

        for j in range(i, exit_index + 1):
            candle = df.iloc[j]

            if is_long:
                stop_hit = candle["low"] <= stop
                target_hit = candle["high"] >= target
            else:
                stop_hit = candle["high"] >= stop
                target_hit = candle["low"] <= target

            # Conservative assumption if both are hit
            if stop_hit:
                exit_price = stop
                exit_reason = "STOP"
                exit_index = j
                break

            if target_hit:
                exit_price = target
                exit_reason = "TARGET"
                exit_index = j
                break

        if exit_price is None:
            exit_price = float(df.iloc[exit_index]["close"])

        direction = 1 if is_long else -1

        gross_pnl = (
            (exit_price - entry)
            * quantity
            * direction
        )

        fees = (
            (entry * quantity + exit_price * quantity)
            * fee_rate
        )

        net_pnl = gross_pnl - fees
        capital += net_pnl

        trades.append({
            "type": signal["signal"],
            "entry": entry,
            "exit": exit_price,
            "reason": exit_reason,
            "pnl": round(net_pnl, 4),
            "capital": round(capital, 4)
        })

        # Do not open overlapping trades
        i = exit_index + 1

        if capital <= 0:
            break

    total = len(trades)
    wins = sum(1 for t in trades if t["pnl"] > 0)
    losses = sum(1 for t in trades if t["pnl"] <= 0)

    win_rate = (wins / total * 100) if total else 0

    return {
        "initial_capital": initial_capital,
        "final_capital": round(capital, 4),
        "net_profit": round(capital - initial_capital, 4),
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate": round(win_rate, 2),
        "trades": trades
    }

