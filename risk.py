
INITIAL_CAPITAL = 20.0
LEVERAGE = 50

RISK_PER_TRADE = 0.01
MAX_RISK_PER_TRADE = 0.02
MAX_OPEN_POSITIONS = 3
MAX_MARGIN_USAGE = 0.30

TRADING_MODE = "DEMO"


def validate_settings():
    if INITIAL_CAPITAL <= 0:
        raise ValueError("Initial capital must be positive")

    if LEVERAGE != 50:
        raise ValueError("Leverage must remain fixed at 50x")

    if TRADING_MODE != "DEMO":
        raise ValueError("Live trading is disabled")

    if not 0 < RISK_PER_TRADE <= MAX_RISK_PER_TRADE:
        raise ValueError("Invalid risk per trade")

    if not 0 < MAX_MARGIN_USAGE <= 1:
        raise ValueError("Invalid margin usage")


def calculate_risk_amount(balance, risk_percent=RISK_PER_TRADE):
    validate_settings()

    balance = float(balance)
    risk_percent = float(risk_percent)

    if balance <= 0:
        return 0.0

    if not 0 < risk_percent <= MAX_RISK_PER_TRADE:
        raise ValueError("Risk percentage exceeds limit")

    return round(balance * risk_percent, 4)


def calculate_position_size(
    balance,
    entry_price,
    stop_loss,
    risk_percent=RISK_PER_TRADE
):
    validate_settings()

    balance = float(balance)
    entry_price = float(entry_price)
    stop_loss = float(stop_loss)

    if balance <= 0:
        raise ValueError("Balance must be positive")

    if entry_price <= 0 or stop_loss <= 0:
        raise ValueError("Invalid entry or stop loss")

    risk_amount = calculate_risk_amount(
        balance,
        risk_percent
    )

    price_distance = abs(entry_price - stop_loss)

    if price_distance <= 0:
        raise ValueError("Entry and stop loss cannot be equal")

    quantity = risk_amount / price_distance

    notional_value = quantity * entry_price

    required_margin = notional_value / LEVERAGE

    max_allowed_margin = balance * MAX_MARGIN_USAGE

    if required_margin > max_allowed_margin:
        quantity = (
            max_allowed_margin * LEVERAGE
        ) / entry_price

        notional_value = quantity * entry_price

        required_margin = notional_value / LEVERAGE

    actual_risk = quantity * price_distance

    return {
        "quantity": round(quantity, 8),
        "notional_value": round(notional_value, 4),
        "required_margin": round(required_margin, 4),
        "risk_amount": round(actual_risk, 4),
        "risk_percent": round(
            (actual_risk / balance) * 100, 4
        ),
        "leverage": LEVERAGE,
        "mode": TRADING_MODE
    }


def calculate_risk_reward(entry, stop_loss, take_profit, signal):
    entry = float(entry)
    stop_loss = float(stop_loss)
    take_profit = float(take_profit)

    if entry <= 0 or stop_loss <= 0 or take_profit <= 0:
        raise ValueError("Prices must be positive")

    signal = signal.upper()

    if signal == "BUY":
        risk = entry - stop_loss
        reward = take_profit - entry

    elif signal == "SELL":
        risk = stop_loss - entry
        reward = entry - take_profit

    else:
        raise ValueError("Signal must be BUY or SELL")

    if risk <= 0 or reward <= 0:
        raise ValueError("Invalid stop loss or take profit")

    return {
        "risk": round(risk, 8),
        "reward": round(reward, 8),
        "risk_reward": round(reward / risk, 2)
    }


def check_position_limit(open_positions):
    validate_settings()

    return len(open_positions) < MAX_OPEN_POSITIONS


def check_margin_limit(balance, used_margin, new_margin):
    balance = float(balance)
    used_margin = float(used_margin)
    new_margin = float(new_margin)

    if balance <= 0:
        return False

    if used_margin < 0 or new_margin < 0:
        return False

    maximum_margin = balance * MAX_MARGIN_USAGE

    return (
        used_margin + new_margin <= maximum_margin
    )


def validate_trade(
    balance,
    entry,
    stop_loss,
    take_profit,
    signal,
    open_positions=None,
    used_margin=0.0
):
    validate_settings()

    if open_positions is None:
        open_positions = []

    if not check_position_limit(open_positions):
        return {
            "approved": False,
            "reason": "Maximum open positions reached"
        }

    try:
        trade_rr = calculate_risk_reward(
            entry,
            stop_loss,
            take_profit,
            signal
        )

        position = calculate_position_size(
            balance,
            entry,
            stop_loss
        )

    except (ValueError, TypeError, ZeroDivisionError) as error:
        return {
            "approved": False,
            "reason": str(error)
        }

    if trade_rr["risk_reward"] < 2.0:
        return {
            "approved": False,
            "reason": "Risk/Reward below 1:2"
        }

    if not check_margin_limit(
        balance,
        used_margin,
        position["required_margin"]
    ):
        return {
            "approved": False,
            "reason": "Insufficient available margin"
        }

    return {
        "approved": True,
        "reason": "Trade passed risk checks",
        "position": position,
        "risk_reward": trade_rr,
        "mode": TRADING_MODE,
        "leverage": LEVERAGE
    }
