
import time
import ccxt

from strategies import analyze_market
from multi_timeframe import analyze_all_timeframes
from paper_trading import PaperTrading


# ASTRA TRADER AI
MODE = "DEMO"
CAPITAL = 20
TIMEFRAMES = ["5m", "15m", "1h", "4h"]
MAX_SYMBOLS = 30
MIN_VOLUME = 100000
SCAN_INTERVAL = 60


def create_exchange():
    return ccxt.weex({
        "enableRateLimit": True,
        "timeout": 30000,
        "options": {"defaultType": "swap"}
    })


def get_symbols(exchange):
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

        volume = tickers.get(symbol, {}).get("quoteVolume") or 0

        if volume >= MIN_VOLUME:
            selected.append((symbol, volume))

    selected.sort(key=lambda x: x[1], reverse=True)
    return [x[0] for x in selected[:MAX_SYMBOLS]]


def get_current_price(exchange, symbol):
    ticker = exchange.fetch_ticker(symbol)
    return ticker.get("last")


def run_bot():
    exchange = create_exchange()
    paper = PaperTrading(
        capital=CAPITAL,
        risk_percent=0.01
    )

    print("ASTRA TRADER AI STARTED")
    print("EXCHANGE: WEEX")
    print("MODE: DEMO")
    print("CAPITAL:", paper.capital, "USDT")

    symbols = get_symbols(exchange)
    print("Markets selected:", len(symbols))

    while True:
        print("\nStarting new scan...")

        prices = {}

        for symbol in symbols:
            try:
                price = get_current_price(exchange, symbol)
                if price:
                    prices[symbol] = price
            except Exception as error:
                print("Price error:", symbol, error)

        # Check existing demo trades
        paper.update_prices(prices)

        for symbol in symbols:
            try:
                result = analyze_all_timeframes(
                    exchange,
                    symbol
                )

                print(
                    symbol,
                    result["signal"],
                    "BUY votes:", result["buy_votes"],
                    "SELL votes:", result["sell_votes"]
                )

                if result["signal"] == "WAIT":
                    continue

                # Use 15m analysis for entry and risk levels
                candles = exchange.fetch_ohlcv(
                    symbol,
                    timeframe="15m",
                    limit=250
                )

                if not candles or len(candles) < 211:
                    continue

                import pandas as pd

                df = pd.DataFrame(
                    candles,
                    columns=[
                        "timestamp", "open", "high",
                        "low", "close", "volume"
                    ]
                )

                df = df.iloc[:-1].copy()
                entry_signal = analyze_market(df)

                if entry_signal["signal"] != result["signal"]:
                    continue

                paper.open_trade(
                    symbol=symbol,
                    side=result["signal"],
                    entry=entry_signal["price"],
                    stop_loss=entry_signal["stop_loss"],
                    take_profit=entry_signal["take_profit"]
                )

            except Exception as error:
                print("Analysis error:", symbol, error)

        print("\nDEMO ACCOUNT REPORT")
        print(paper.report())

        print("Waiting for next scan...")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    try:
        run_bot()
    except KeyboardInterrupt:
        print("Astra stopped.")
    except Exception as error:
        print("BOT ERROR:", error)

