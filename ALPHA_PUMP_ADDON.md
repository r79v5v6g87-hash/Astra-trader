# Astra Alpha + Pump/Dump signal add-on

This is an isolated add-on on branch \`feature/alpha-pump-signal-engine\`.
It does not modify the existing scanner, strategies, settings, journals, or
workflow on the default branch.

## What it does

- Reads Binance's public Alpha token directory.
- Matches Binance Alpha tokens to active USDT-margined perpetual contracts on both WEEX and Binance.
- Scans liquid WEEX and Binance USDT perpetuals independently for 5-minute pump/dump activity using closed candles and relative volume. Binance Alpha assets are also checked on either venue, including Alpha assets outside the general volume shortlist.
- Every alert identifies its exchange. Binance spot-only listings are excluded; this add-on currently analyzes perpetual futures only.
- Uses a lighter confirmation path: 15m is the entry timeframe, while 1h
  only blocks a clearly opposite signal. It checks score, volume, and at
  least one price-structure/SMC clue, plus a valid trade plan and 1:2 R:R.
  Alpha membership or a pump/dump event finds the asset; it never forces a
  LONG or SHORT.
- Sends manual-only Telegram setups with Entry, Stop Loss, TP1 and rating.
- Keeps a separate JSONL signal journal and outcome tracker, including the originating exchange.
- Logs per-candidate rejection reasons and exchange-specific discovery counts to diagnose zero-signal runs.

## Run

GitHub Actions workflow: **Astra Alpha Pump-Dump Add-on**.
Run it manually from the feature branch or let its five-minute schedule run.

Required repository Actions secrets:
- \`TELEGRAM_BOT_TOKEN\`
- \`TELEGRAM_CHAT_ID\`

Optional settings are documented in the workflow. No exchange API key is
required because market data is public. This add-on never places live or demo
orders; it only publishes analysis.

## Outcome tracker limitation

TP1/SL outcomes are estimated from periodic ticker observations. They are not
exchange fills and can miss price movement between scans. Treat the win rate as
an observed monitoring metric, not a verified execution backtest.
