# Astra Trader AI

Astra is an experimental, signal-only crypto market research project. It reads public market data and sends manual-review alerts to Telegram. **It does not place exchange orders and does not manage a real trading account.**

## Current signal workflow

- Scans WEEX USDT perpetual markets using closed candles.
- Uses price structure and Smart Money Concepts as primary context, with indicators as supporting confirmation.
- Sends candidate LONG/SHORT setups with entry, stop-loss and up to four take-profit levels.
- Tracks every issued setup after publication, including setups whose contracts later fall outside the volume-ranked scan universe.
- Sends a separate Telegram update when TP1, TP2, TP3 or TP4 is reached, when stop-loss is hit, when the signal expires, or when SL and TP are both inside the same candle and the order cannot be established.
- Keeps an outcome journal for later performance analysis. Ambiguous candles are not counted as wins or losses.
- Repeated Telegram outcome notifications remain queued and are retried until Telegram confirms delivery.

## Signal monitoring

The GitHub Actions workflow runs on a 15-minute schedule (GitHub may delay scheduled jobs). Each run checks closed 15-minute candles for active signals. The default signal validity is 24 hours and can be changed with `ASTRA_SIGNAL_TTL_HOURS`. A target update does not close the signal unless all defined targets have been reached; the signal remains monitored for later targets or stop-loss.

## Required GitHub Actions secrets

Add these in the repository's Actions secrets:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never put bot tokens, exchange secrets, or passwords in source code or commit history.

## Safety

- Public market data only; no exchange orders are submitted.
- Alerts are research candidates, not guaranteed outcomes or personalized financial advice.
- Price movement inside one OHLC candle does not reveal the exact order of intrabar events. When both SL and TP are touched in the same candle, Astra records an ambiguous outcome instead of inventing a win or loss.
- Historical outcomes do not guarantee future performance.

## Development

Run syntax checks and tests:

```bash
python -m compileall -q .
python -m unittest discover -s tests -v
```
