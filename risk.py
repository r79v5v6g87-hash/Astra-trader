
def calculate_position_size(
    capital,
    risk_percent,
    entry_price,
    stop_loss
):
    """Calculate position size using a fixed percentage of capital."""

    if capital <= 0:
        raise ValueError("Capital must be positive")

    if not 0 < risk_percent <= 1:
        raise ValueError("Risk percent must be between 0 and 1")

    if entry_price <= 0 or stop_loss <= 0:
        raise ValueError("Prices must be positive")

    risk_amount = capital * risk_percent

    price_distance = abs(entry_price - stop_loss)

    if price_distance == 0:
        raise ValueError("Entry and stop loss cannot be equal")

    quantity = risk_amount / price_distance

    position_value = quantity * entry_price

    return {
        "risk_amount": round(risk_amount, 4),
        "quantity": round(quantity, 8),
        "position_value": round(position_value, 4)
    }


def calculate_risk_reward(entry, stop_loss, take_profit):
    """Calculate risk/reward ratio."""

    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)

    if risk == 0:
        return 0

    return round(reward / risk, 2)


def validate_trade(
    capital,
    entry,
    stop_loss,
    take_profit,
    max_risk_percent=0.01
):
    """Validate a demo trade before execution."""

    if capital <= 0 or entry <= 0:
        return False

    if stop_loss <= 0 or take_profit <= 0:
        return False

    if entry == stop_loss or entry == take_profit:
        return False

    risk = abs(entry - stop_loss) / entry

    if risk > 0.10:
        return False

    if risk > max_risk_percent:
        return False

    return True
