
import json
import os
from datetime import datetime, timezone


class PaperTrading:

    def __init__(self, capital=20, risk_percent=0.01):
        self.initial_capital = float(capital)
        self.capital = float(capital)
        self.risk_percent = float(risk_percent)
        self.open_trades = []
        self.closed_trades = []

        self.file = "paper_trades.json"
        self.load()

    def load(self):
        if not os.path.exists(self.file):
            return

        try:
            with open(self.file, "r") as f:
                data = json.load(f)

            self.capital = data.get(
                "capital", self.initial_capital
            )
            self.open_trades = data.get("open_trades", [])
            self.closed_trades = data.get("closed_trades", [])

        except (json.JSONDecodeError, OSError):
            print("Could not load saved demo trades.")

    def save(self):
        data = {
            "initial_capital": self.initial_capital,
            "capital": self.capital,
            "open_trades": self.open_trades,
            "closed_trades": self.closed_trades
        }

        with open(self.file, "w") as f:
            json.dump(data, f, indent=4)

    def open_trade(
        self,
        symbol,
        side,
        entry,
        stop_loss,
        take_profit
    ):
        if side not in ("BUY", "SELL"):
            return False

        if any(t["symbol"] == symbol for t in self.open_trades):
            return False

        entry = float(entry)
        stop_loss = float(stop_loss)
        take_profit = float(take_profit)

        if min(entry, stop_loss, take_profit) <= 0:
            return False

        if side == "BUY":
            if not stop_loss < entry < take_profit:
                return False
        else:
            if not take_profit < entry < stop_loss:
                return False

        risk_amount = self.capital * self.risk_percent
        distance = abs(entry - stop_loss)

        quantity = risk_amount / distance

        trade = {
            "symbol": symbol,
            "side": side,
            "entry": entry,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "quantity": quantity,
            "opened_at": datetime.now(
                timezone.utc
            ).isoformat()
        }

        self.open_trades.append(trade)
        self.save()

        print("DEMO TRADE OPENED:", symbol, side)
        return True

    def update_prices(self, prices, fee_rate=0.001):
        remaining = []

        for trade in self.open_trades:
            symbol = trade["symbol"]

            if symbol not in prices:
                remaining.append(trade)
                continue

            price = float(prices[symbol])

            if price <= 0:
                remaining.append(trade)
                continue

            side = trade["side"]
            stop = trade["stop_loss"]
            target = trade["take_profit"]

            reason = None
            exit_price = price

            if side == "BUY":
                if price <= stop:
                    exit_price = stop
                    reason = "STOP"
                elif price >= target:
                    exit_price = target
                    reason = "TARGET"

            else:
                if price >= stop:
                    exit_price = stop
                    reason = "STOP"
                elif price <= target:
                    exit_price = target
                    reason = "TARGET"

            if reason is None:
                remaining.append(trade)
                continue

            direction = 1 if side == "BUY" else -1

            gross = (
                (exit_price - trade["entry"])
                * trade["quantity"]
                * direction
            )

            fees = (
                (trade["entry"] + exit_price)
                * trade["quantity"]
                * fee_rate
            )

            pnl = gross - fees

            self.capital += pnl

            closed = dict(trade)
            closed.update({
                "exit": exit_price,
                "reason": reason,
                "pnl": round(pnl, 4),
                "closed_at": datetime.now(
                    timezone.utc
                ).isoformat()
            })

            self.closed_trades.append(closed)

            print(
                "DEMO TRADE CLOSED:",
                symbol,
                reason,
                "PnL:",
                round(pnl, 4)
            )

        self.open_trades = remaining
        self.save()

    def report(self):
        wins = sum(
            1 for t in self.closed_trades
            if t["pnl"] > 0
        )

        total = len(self.closed_trades)
        losses = total - wins

        win_rate = (
            wins / total * 100 if total else 0
        )

        return {
            "initial_capital": self.initial_capital,
            "current_capital": round(self.capital, 4),
            "net_profit": round(
                self.capital - self.initial_capital, 4
            ),
            "open_trades": len(self.open_trades),
            "closed_trades": total,
            "wins": wins,
            "losses": losses,
            "win_rate": round(win_rate, 2)
        }
