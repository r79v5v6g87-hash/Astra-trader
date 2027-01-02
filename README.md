# Astra Trader AI

Astra is an experimental crypto market research and **manual signal** system. It uses public market data and Telegram notifications. It never submits exchange orders and does not connect to a live trading account.

## Modular architecture

- `data/`: WEEX perpetual market data, Binance announcements, Binance Alpha, market cache and news.
- `engines/`: market scanning, price action, Smart Money Concepts, volume, liquidity, multi-timeframe and event analysis. The free deterministic analyst summarizes evidence; no paid AI API is required.
- `signals/`: signal generation, transparent score, entry/exit checks and final validation.
- `telegram/`: signal notifications, formatting and hourly performance reports.
- `performance/`: persistent signal journal, backtest adapter and outcome analytics.
- `database/`: atomic JSON storage helpers.
- Existing root modules remain compatibility/runtime implementations while the modular layer is introduced and tested.

## Signal workflow

- Scans WEEX USDT perpetual markets using closed candles.
- Price action and SMC are primary; indicators and volume are supporting evidence.
- Sends candidate LONG/SHORT setups with entry, stop-loss and up to four take-profit levels.
- Applies a 5m anti-chase/retest filter: rejects overextended trigger candles and requires a directional EMA20 or reclaimed-level retest before publishing.
- Records entry extension, 5m ATR, candle impulse size and retest evidence in each signal for later diagnostics.
- Tracks published setups, including those outside the current volume-ranked universe.
- Sends Telegram updates for TP1–TP4, stop-loss, expiry and ambiguous same-candle events.
- Keeps a persistent outcome journal. Ambiguous candles are not counted as wins or losses.
- Failed outcome notifications are queued and retried.

## Scheduling

- `.github/workflows/scanner.yml`: scheduled scan every 15 minutes (GitHub may delay scheduled jobs).
- `.github/workflows/hourly_report.yml`: hourly Telegram performance summary.
- GitHub Actions is scheduled execution, not an always-on server. Delivery depends on workflow execution and Telegram availability.

## Required GitHub Actions secrets

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never place tokens, passwords or exchange secrets in source code.

## Safety and validation

- Signal-only; no real or demo exchange orders are sent by this modular architecture.
- Alerts are not guaranteed outcomes or personalized financial advice.
- If one OHLC candle touches both SL and TP, event order is unknown; Astra records an ambiguous result.
- Signal expiry defaults to 24 hours and can be configured with `ASTRA_SIGNAL_TTL_HOURS`.
- Historical results do not guarantee future performance.

Run checks:

```bash
python -m compileall -q .
python -m unittest discover -s tests -v
```
