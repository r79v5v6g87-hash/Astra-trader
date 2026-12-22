
import time
import ccxt
import pandas as pd

from strategies import analyze_market

# ASTRA TRADER AI
MODE = "DEMO"
DEMO_CAPITAL = 20
TIMEFRAME = "15m"
CANDLE_LIMIT = 250
MAX_SYMBOLS = 100
MIN_QUOTE_VOLUME = 100000


def create_exchange():
    return ccxt.weex({
        "enableRateLimit": True,
        "timeout": 30000,
        "options": {
            "defaultType": "swap"
        }
    })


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

        if volume < MIN_QUOTE_VOLUME:
            continue

        selected.append((symbol, volume))

    selected.sort(key=lambda item: item[1], reverse=True)

    return [item[0] for item in selected[:MAX_SYMBOLS]]


def analyze_symbol(exchange, symbol):
    try:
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

        # Ignore the unfinished candle
        df = df.iloc[:-1].copy()

        result = analyze_market(df)

        if result["signal"] == "WAIT":
            return None

        return {
            "symbol": symbol,
            "signal": result["signal"],
            "score": result["score"],
            "price": result["price"],
            "stop_loss": result["stop_loss"],
            "take_profit": result["take_profit"],
            "reasons": result["reasons"]
        }

    except Exception as error:
        print("Error:", symbol, error)
        return None


def run_scanner():
    exchange = create_exchange()

    print("=" * 45)
    print("       ASTRA TRADER AI")
    print("=" * 45)

    print("EXCHANGE: WEEX")
    print("MARKET: USDT PERPETUAL")
    print("MODE:", MODE)
    print("DEMO CAPITAL:", DEMO_CAPITAL, "USDT")
    print("TIMEFRAME:", TIMEFRAME)

    symbols = get_symbols(exchange)

    print("Markets found:", len(symbols))

    signals = []

    for number, symbol in enumerate(symbols, start=1):
        print(f"[{number}/{len(symbols)}] Scanning {symbol}")

        result = analyze_symbol(exchange, symbol)

        if result:
            signals.append(result)

        time.sleep(0.1)

    signals.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    print("\n========== WEEX SIGNALS ==========")

    if not signals:
        print("No strong signals. WAIT.")

    for item in signals:
        print("\nMarket:", item["symbol"])
        print("Signal:", item["signal"])
        print("Score:", item["score"])
        print("Price:", item["price"])
        print("Stop Loss:", item["stop_loss"])
        print("Take Profit:", item["take_profit"])
        print("Reasons:", item["reasons"])

    print("\n========== SCAN COMPLETE ==========")


if __name__ == "__main__":
    try:
        run_scanner()
    except KeyboardInterrupt:
        print("Scanner stopped.")
    except Exception as error:
        print("BOT ERROR:", error)
