
LEVERAGE = 50
MIN_RISK_REWARD = 2.0
DEFAULT_RISK_PERCENT = 0.01


def calculate_position_size(
    capital,
    risk_percent,
    entry_price,
    stop_loss
):
    """Calculate position size with fixed 50x leverage."""

    if capital <= 0:
        raise ValueError("Capital must be positive")

    if not 0 < risk_percent <= 0.01:
        raise ValueError("Risk cannot exceed 1%")

    if entry_price <= 0 or stop_loss <= 0:
        raise ValueError("Prices must be positive")

    price_distance = abs(entry_price - stop_loss)

    if price_distance == 0:
        raise ValueError("Entry and stop loss cannot be equal")

    risk_amount = capital * risk_percent

    quantity = risk_amount / price_distance

    position_value = quantity * entry_price

    margin_required = position_value / LEVERAGE

    if margin_required > capital:
        raise ValueError("Insufficient capital for required margin")

    return {
        "risk_amount": round(risk_amount, 4),
        "risk_percent": risk_percent * 100,
        "quantity": round(quantity, 8),
        "position_value": round(position_value, 4),
        "margin_required": round(margin_required, 4),
        "leverage": LEVERAGE
    }


def calculate_risk_reward(entry, stop_loss, take_profit):
    """Calculate risk/reward ratio."""

    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)

    if risk <= 0 or reward <= 0:
        return 0

    return round(reward / risk, 2)


def validate_trade(
    capital,
    entry,
    stop_loss,
    take_profit,
    max_risk_percent=DEFAULT_RISK_PERCENT
):
    """Validate a demo trade before execution."""

    if capital <= 0 or entry <= 0:
        return False

    if stop_loss <= 0 or take_profit <= 0:
        return False

    if not 0 < max_risk_percent <= DEFAULT_RISK_PERCENT:
        return False

    # Detect trade direction
    is_long = stop_loss < entry < take_profit
    is_short = take_profit < entry < stop_loss

    if not (is_long or is_short):
        return False

    # Calculate percentage risk
    risk = abs(entry - stop_loss) / entry

    if risk <= 0:
        return False

    # Maximum allowed risk
    if risk > max_risk_percent:
        return False

    # Risk/Reward validation
    risk_reward = calculate_risk_reward(
        entry,
        stop_loss,
        take_profit
    )

    if risk_reward < MIN_RISK_REWARD:
        return False

    # Position size and margin validation
    try:
        position = calculate_position_size(
            capital=capital,
            risk_percent=max_risk_percent,
            entry_price=entry,
            stop_loss=stop_loss
        )
    except ValueError:
        return False

    if position["margin_required"] > capital:
        return False

    return True


def get_risk_report(
    capital,
    entry,
    stop_loss,
    take_profit,
    risk_percent=DEFAULT_RISK_PERCENT
):
    """Generate complete demo trade risk report."""

    valid = validate_trade(
        capital,
        entry,
        stop_loss,
        take_profit,
        risk_percent
    )

    if not valid:
        return {
            "valid": False,
            "reason": "Trade rejected by risk management"
        }

    position = calculate_position_size(
        capital,
        risk_percent,
        entry,
        stop_loss
    )

    risk_reward = calculate_risk_reward(
        entry,
        stop_loss,
        take_profit
    )

    return {
        "valid": True,
        "leverage": LEVERAGE,
        "risk_reward": risk_reward,
        "position_size": position["quantity"],
        "position_value": position["position_value"],
        "margin_required": position["margin_required"],
        "risk_amount": position["risk_amount"],
        "risk_percent": position["risk_percent"],
        "entry": entry,
        "stop_loss": stop_loss,
        "take_profit": take_profit
    }
