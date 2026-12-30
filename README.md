# Astra Trader AI — Signal Intelligence

Experimental research scanner. No profit is guaranteed. Not approved for live trading.

Astra is a manual-signal research assistant. It reads public market data and presents LONG/SHORT candidates for a human to review. It does not submit exchange orders and does not need exchange API keys.

## Signal engine
- Scans liquid USDT-settled WEEX perpetual markets, ranked by reported quote volume.
- Uses closed candles only across 5m, 15m, 1h and 4h.
- Requires 1h and 4h direction agreement plus at least 3 of 4 timeframe votes.
- Uses EMA, RSI, MACD, VWAP, volume, confirmed swings, BOS/CHoCH, FVG, liquidity sweeps and order-block signals.
- Prints entry, stop loss, up to four structure/ATR targets, TP1 risk/reward, timeframe votes, reasons and warnings.
- Rejects invalid levels and setups with TP1 R:R below 1:2.
- Deduplicates signals and journals subsequent stop/target outcomes. Same-candle stop/target ambiguity is handled conservatively by counting the stop first.

## Market and news briefing\n- Checks BTC and ETH 4h structure using EMA20/EMA50 to classify broad conditions as risk-on, risk-off or mixed.\n- Reads recent public RSS headlines from CoinDesk, Cointelegraph and CryptoSlate, applies simple positive/negative keyword scoring, and sends a Telegram brief on regime/sentiment changes or at least every four hours.\n- News sentiment is a headline filter, not a verified prediction; RSS feeds can be delayed, incomplete or unavailable.\n\n## Official listing announcements
- Checks Binance official spot-coin listing announcements through its public announcement feed (catalog 48).
- Filters out futures, margin and trading-pair-only notices; sends recent official listing announcements to Telegram with the source link and deduplication.
- Public announcement feeds can be delayed or changed by Binance. This is not a pre-listing leak or a guarantee of price movement.

## Binance Alpha
- Reads Binance's public Alpha token list without an API key.
- Applies transparent watchlist heuristics to reported momentum, volume, liquidity and extension risk.
- Alpha scores are not entry signals or win probabilities. Low-liquidity and already-extended tokens are flagged rather than chased.

## TGE and token unlocks
The event feed is intentionally source-verified rather than fabricated. Add entries to data/event_watchlist.json only when the project/team or a reputable data provider has published the exact UTC date and an HTTPS source URL. The starter feed is empty; this version does not claim to provide a complete automatic unlock calendar.

Example event:
{"project":"Example","event_type":"TOKEN_UNLOCK","event_date_utc":"2027-01-15T12:00:00Z","source_url":"https://official-project.example/blog/unlock"}

## Run locally
pip install -r requirements.txt
python -m compileall -q .
python -m unittest discover -s tests -v
python signal_bot.py

## GitHub Actions
The scanner runs once when manually dispatched and every 15 minutes on its schedule. Each run exits after one scan; it does not keep a permanent process open. Signal journal files are committed to the dedicated astra-intelligence-v1 branch so later runs can continue evaluating previous signals. GitHub scheduled jobs may be delayed or skipped during heavy load.

To run manually: GitHub repository → Actions → Astra Trader AI — Signal Scanner → Run workflow. Select branch astra-intelligence-v1.

## Important limitations
- Confirmation labels are rule-based labels, not statistically calibrated probabilities.
- Alpha data may be incomplete, stale, manipulated or illiquid.
- The TGE/unlock watchlist is manual and source-verified, not a full live calendar.\n- News uses public RSS and simple keyword scoring; it can miss context, rumors, paywalled reports and breaking updates.
- Paper tracking cannot fully model fees, slippage, funding, spreads, execution delay or exchange outages.
- Review order-book depth, spread, funding, token contract, news and exchange availability before considering any setup.
- No live order execution is implemented. Never add live trading keys to GitHub Actions.

## Security
Never commit API keys, secrets, passwords, seed phrases or personal account information.
