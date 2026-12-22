
import json
import urllib.request
import urllib.parse
import time

# ASTRA TRADER AI
# Version 0.1 - WEEX Demo Market Scanner
# No real orders. No API keys required.

BASE_URL = "https://api-sim.weex.com"
QUOTE_ASSET = "USDT"
TOP_COINS = 20


def api_get(endpoint, params=None):
    """Send a public GET request to WEEX."""
    params = params or {}
    query = urllib.parse.urlencode(params)
    url = BASE_URL + endpoint

    if query:
        url += "?" + query

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Astra-Trader-AI/0.1"}
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def get_usdt_symbols():
    """Get supported USDT perpetual contracts."""
    data = api_get("/capi/v3/market/exchangeInfo")

    symbols = []

    for item in data.get("symbols", []):
        if (
            item.get("quoteAsset") == QUOTE_ASSET
            and item.get("contractType") == "PERPETUAL"
        ):
            symbols.append(item["symbol"])

    return symbols


def get_market_tickers():
    """Get 24-hour market statistics."""
    return api_get("/capi/v3/market/ticker/24hr")


def scan_market():
    print("\n" + "=" * 48)
    print("       ASTRA TRADER AI")
    print("       WEEX DEMO MARKET SCANNER")
    print("=" * 48)

    print("\nConnecting to WEEX Demo API...")

    symbols = get_usdt_symbols()
    tickers = get_market_tickers()

    allowed = set(symbols)
    results = []

    for coin in tickers:
        symbol = coin.get("symbol", "")

        if symbol not in allowed:
            continue

        try:
            price = float(coin["lastPrice"])
            change = float(coin["priceChangePercent"])
            volume = float(coin["quoteVolume"])

            results.append({
                "symbol": symbol,
                "price": price,
                "change": change,
                "volume": volume
            })

        except (ValueError, KeyError, TypeError):
            continue

    # Sort by 24-hour trading volume
    results.sort(
        key=lambda item: item["volume"],
        reverse=True
    )

    print("\nUSDT perpetual contracts found:", len(results))
    print("\nTOP 20 MARKETS BY VOLUME")
    print("-" * 48)

    for coin in results[:TOP_COINS]:
        print(
            f'{coin["symbol"]:14} '
            f'Price: {coin["price"]:<12g} '
            f'Change: {coin["change"]:+.2f}%'
        )

    print("-" * 48)
    print("Market scan completed.")
    print("Trading: DISABLED")
    print("Mode: DEMO DATA ONLY")


def main():
    while True:
        try:
            scan_market()
        except Exception as error:
            print("\nConnection error:", error)

        print("\nNext scan in 60 seconds.")
        time.sleep(60)


if __name__ == "__main__":
    main()
