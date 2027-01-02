# Astra Live Flow Detector

This is an isolated, alert-only WebSocket worker. It does not place orders and does not change the existing five-minute Alpha/Pump-Dump GitHub Actions scanner.

## What it watches

- WEEX public futures trade stream: aggressive-buy/sell trade flow.
- Binance USD-M futures aggregate trade stream: taker-side flow.
- Rolling 1m/3m price impulse and 1m notional-volume anomaly.
- Independent reconnect/backoff per exchange, Telegram alert cooldown and WEEX application-level PONG handling.

The first alert for a market requires a rolling baseline to build (up to about 13 minutes). The detector is deliberately conservative: it requires elevated notional volume, price movement and aligned aggressive flow. It is an early anomaly alert, not a trade entry or a promise of continuation.

## Run as a persistent worker

GitHub Actions is not used for the live socket process: scheduled jobs start too infrequently and hosted jobs are not a reliable always-on daemon. Run this container on a persistent worker/VPS:

\`\`\`sh
docker build -f Dockerfile.live -t astra-live-flow .
docker run -d --restart unless-stopped \
  -e TELEGRAM_BOT_TOKEN=... \
  -e TELEGRAM_CHAT_ID=... \
  --name astra-live-flow astra-live-flow
\`\`\`

Set the Telegram values as secret environment variables in the hosting provider; do not commit them to GitHub. The worker uses public market data only and needs no exchange API keys.

## Optional environment settings

- \`ASTRA_LIVE_MAX_SYMBOLS\` (default 60 per venue)
- \`ASTRA_LIVE_MIN_BASELINE_USDT\` (default 15000)
- \`ASTRA_LIVE_VOLUME_MULTIPLE\` (default 3.0)
- \`ASTRA_LIVE_MIN_MOVE_1M_PCT\` (default 0.35)
- \`ASTRA_LIVE_MIN_MOVE_3M_PCT\` (default 0.60)
- \`ASTRA_LIVE_FLOW_THRESHOLD\` (default 0.65)
- \`ASTRA_LIVE_ALERT_COOLDOWN\` (default 600 seconds)

If Binance is unreachable from the host/network, its connection retries independently; WEEX remains active. Market-universe discovery is also independent per venue.

## Validation

Run:

\`\`\`sh
pip install -r requirements-live.txt
python -m py_compile live_flow_detector.py tests/test_live_flow_detector.py
python -m unittest discover -s tests -p "test_live_flow_detector.py" -v
\`\`\`
