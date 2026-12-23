
import time
import ccxt
import pandas as pd

from strategies import analyze_market
from multi_timeframe import analyze_all_timeframes
from paper_trading import PaperTrading
from dashboard import show_dashboard


# =====================================
# ASTRA TRADER AI SETTINGS
# =====================================

MODE = "DEMO"
CAPITAL = 20
RISK_PERCENT = 0.01

MAX_SYMBOLS = 30
MIN_VOLUME = 100000

TIMEFRAME = "15m"
CANDLE_LIMIT = 250

SCAN_INTERVAL = 300


# =====================================
# WEEX CONNECTION
# =====================================

def create_exchange():
    return ccxt.weex({
        "enableRateLimit": True,
        "timeout": 30000,
        "options": {
            "defaultType": "swap"
        }
    })


# =====================================
# MARKET SCANNER
# =====================================

def get_symbols(exchange):

    print("Loading WEEX markets...")

    markets = exchange.load_markets()
    tickers = exchange.fetch_tickers()

    selected = []

    for symbol, market in markets.items():

        if not market.get("active"):
            continue

        if not market.get("swap"):
            continue

        if not market.get("linear"):
            continue

        if market.get("settle") != "USDT":
            continue

        ticker = tickers.get(symbol, {})
        volume = ticker.get("quoteVolume") or 0

        if volume >= MIN_VOLUME:
            selected.append((symbol, volume))

    selected.sort(
        key=lambda item: item[1],
        reverse=True
    )

    return [
        item[0]
        for item in selected[:MAX_SYMBOLS]
    ]


# =====================================
# PRICE FETCHER
# =====================================

def get_current_price(exchange, symbol):

    ticker = exchange.fetch_ticker(symbol)

    return ticker.get("last")


# =====================================
# SINGLE MARKET ANALYSIS
# =====================================

def analyze_single_market(exchange, symbol):

    candles = exchange.fetch_ohlcv(
        symbol,
        timeframe=TIMEFRAME,
        limit=CANDLE_LIMIT
    )

    if not candles or len(candles) < 211:
        return None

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

    return analyze_market(df)


# =====================================
# DISPLAY ANALYSIS AND TRADE LEVELS
# =====================================

def show_trade_plan(result):

    if not result:
        print("15m Analysis: Not available")
        return

    signal = result.get("signal", "WAIT")

    entry = result.get("price")
    stop_loss = result.get("stop_loss")
    take_profit = result.get("take_profit")

    print("\n========== ASTRA TRADE PLAN ==========")

    print("15m Signal:", signal)

    print("Entry Price:", entry if entry is not None else "N/A")

    print("Stop Loss:", stop_loss if stop_loss is not None else "N/A")

    print("Take Profit:", take_profit if take_profit is not None else "N/A")

    # Calculate Risk / Reward
    try:

        entry = float(entry)
        stop_loss = float(stop_loss)
        take_profit = float(take_profit)

        if signal == "BUY":

            risk = entry - stop_loss
            reward = take_profit - entry

        elif signal == "SELL":

            risk = stop_loss - entry
            reward = entry - take_profit

        else:

            risk = 0
            reward = 0

        if risk > 0 and reward > 0:

            rr = reward / risk

            print("Risk / Reward: 1:{:.2f}".format(rr))

        else:

            print("Risk / Reward: N/A")

    except (TypeError, ValueError):

        print("Risk / Reward: N/A")

    print("======================================\n")


# =====================================
# MAIN ASTRA ENGINE
# =====================================

def run_bot():

    exchange = create_exchange()

    paper = PaperTrading(
        capital=CAPITAL,
        risk_percent=RISK_PERCENT
    )

    print("=" * 50)
    print("          ASTRA TRADER AI")
    print("=" * 50)

    print("EXCHANGE: WEEX")
    print("MODE:", MODE)
    print("CAPITAL:", CAPITAL, "USDT")
    print("LEVERAGE TARGET: 50x")
    print("TIMEFRAMES: 5m / 15m / 1h / 4h")
    print("SCAN INTERVAL:", SCAN_INTERVAL, "seconds")

    symbols = get_symbols(exchange)

    print("Markets selected:", len(symbols))

    # =================================
    # CONTINUOUS SCANNING
    # =================================

    while True:

        print("\nStarting new market scan...")

        prices = {}

        # Update open demo positions
        for trade in paper.open_trades:

            symbol = trade["symbol"]

            try:

                price = get_current_price(
                    exchange,
                    symbol
                )

                if price:
                    prices[symbol] = price

            except Exception as error:

                print("Price error:", symbol, error)

        paper.update_prices(prices)

        # Scan selected markets
        for number, symbol in enumerate(
            symbols,
            start=1
        ):

            print(
                f"\n[{number}/{len(symbols)}] "
                f"Analyzing {symbol}"
            )

            try:

                # Multi-timeframe analysis
                result = analyze_all_timeframes(
                    exchange,
                    symbol
                )

                print("MTF Signal:", result["signal"])
                print("BUY votes:", result["buy_votes"])
                print("SELL votes:", result["sell_votes"])

                # 15m analysis
                entry_signal = analyze_single_market(
                    exchange,
                    symbol
                )

                # Display Entry, SL, TP and R:R
                show_trade_plan(entry_signal)

                if result["signal"] == "WAIT":

                    print("MTF decision: WAIT. No trade.")

                    continue

                if not entry_signal:

                    print("15m analysis unavailable.")

                    continue

                # Confirm direction
                if entry_signal["signal"] != result["signal"]:

                    print("Signal conflict. Skipping.")

                    continue

                # Open demo position
                opened = paper.open_trade(
                    symbol=symbol,
                    side=result["signal"],
                    entry=entry_signal["price"],
                    stop_loss=entry_signal["stop_loss"],
                    take_profit=entry_signal["take_profit"]
                )

                if opened:

                    print("DEMO POSITION CREATED:", symbol)

                else:

                    print("DEMO POSITION NOT OPENED:", symbol)

            except Exception as error:

                print(
                    "Analysis error:",
                    symbol,
                    error
                )

            time.sleep(0.2)

        # =================================
        # DASHBOARD
        # =================================

        show_dashboard(paper)

        print("\nScan completed.")

        print(
            "Next scan in",
            SCAN_INTERVAL,
            "seconds."
        )

        time.sleep(SCAN_INTERVAL)


# =====================================
# START ASTRA
# =====================================

if __name__ == "__main__":

    try:

        run_bot()

    except KeyboardInterrupt:

        print("\nAstra stopped by user.")

    except Exception as error:

        print("\nASTRA ERROR:", error)
