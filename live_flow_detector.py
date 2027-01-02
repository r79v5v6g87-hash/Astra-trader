"""Astra live trade-flow anomaly watcher.

Manual-alerts only. Uses public WEEX and Binance USD-M trade streams.
Run as a persistent worker (not a scheduled GitHub Actions job).
"""
import asyncio
import json
import logging
import os
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass

import ccxt
import websockets

WEEX_WS = "wss://ws-contract.weex.com/v3/ws/public"
BINANCE_WS = "wss://fstream.binance.com/market/stream"
MAX_SYMBOLS = int(os.getenv("ASTRA_LIVE_MAX_SYMBOLS", "60"))
MIN_BASELINE_NOTIONAL = float(os.getenv("ASTRA_LIVE_MIN_BASELINE_USDT", "15000"))
VOLUME_MULTIPLE = float(os.getenv("ASTRA_LIVE_VOLUME_MULTIPLE", "3.0"))
MIN_MOVE_1M = float(os.getenv("ASTRA_LIVE_MIN_MOVE_1M_PCT", "0.35"))
MIN_MOVE_3M = float(os.getenv("ASTRA_LIVE_MIN_MOVE_3M_PCT", "0.60"))
FLOW_THRESHOLD = float(os.getenv("ASTRA_LIVE_FLOW_THRESHOLD", "0.65"))
ALERT_COOLDOWN = int(os.getenv("ASTRA_LIVE_ALERT_COOLDOWN", "600"))
WINDOW_SECONDS = 16 * 60
LOG_LEVEL = os.getenv("ASTRA_LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("astra-live")


@dataclass
class Trade:
    ts: float
    price: float
    notional: float
    is_sell: bool


class FlowDetector:
    """Rolling trade tape with volume, price impulse and taker imbalance checks."""

    def __init__(self):
        self.trades = defaultdict(deque)
        self.last_alert = {}

    def add_trade(self, venue, symbol, ts_ms, price, notional, is_sell):
        if price <= 0 or notional <= 0:
            return None
        now = ts_ms / 1000.0 if ts_ms else time.time()
        key = (venue, symbol)
        tape = self.trades[key]
        tape.append(Trade(now, price, notional, is_sell))
        cutoff = now - WINDOW_SECONDS
        while tape and tape[0].ts < cutoff:
            tape.popleft()
        return self.evaluate(key, tape, now)

    def evaluate(self, key, tape, now):
        if len(tape) < 8:
            return None
        recent_1m = [t for t in tape if t.ts >= now - 60]
        recent_3m = [t for t in tape if t.ts >= now - 180]
        baseline = [t for t in tape if now - 960 <= t.ts < now - 180]
        if len(recent_1m) < 4 or len(recent_3m) < 8 or not baseline:
            return None

        # Normalize to one-minute notional over the preceding 13 minutes.
        baseline_notional = sum(t.notional for t in baseline) / 13.0
        recent_notional = sum(t.notional for t in recent_1m)
        if baseline_notional < MIN_BASELINE_NOTIONAL:
            return None
        volume_ratio = recent_notional / max(baseline_notional, 1.0)

        old_1m = next((t for t in tape if t.ts <= now - 55), None)
        old_3m = next((t for t in tape if t.ts <= now - 165), None)
        latest = tape[-1]
        move_1m = ((latest.price / old_1m.price) - 1) * 100 if old_1m else 0.0
        move_3m = ((latest.price / old_3m.price) - 1) * 100 if old_3m else 0.0

        buy_value = sum(t.notional for t in recent_1m if not t.is_sell)
        sell_value = sum(t.notional for t in recent_1m if t.is_sell)
        total = buy_value + sell_value
        buy_ratio = buy_value / total if total else 0.5
        sell_ratio = sell_value / total if total else 0.5

        direction = None
        if (move_1m >= MIN_MOVE_1M or move_3m >= MIN_MOVE_3M) and buy_ratio >= FLOW_THRESHOLD:
            direction = "PUMP"
        elif (move_1m <= -MIN_MOVE_1M or move_3m <= -MIN_MOVE_3M) and sell_ratio >= FLOW_THRESHOLD:
            direction = "DUMP"
        if not direction or volume_ratio < VOLUME_MULTIPLE:
            return None

        alert_key = (key[0], key[1], direction)
        if now - self.last_alert.get(alert_key, 0) < ALERT_COOLDOWN:
            return None
        self.last_alert[alert_key] = now

        score = 0
        score += 2 if volume_ratio >= 3 else 1
        score += 1 if volume_ratio >= 5 else 0
        score += 2 if abs(move_1m) >= MIN_MOVE_1M else 1
        score += 1 if abs(move_3m) >= MIN_MOVE_3M else 0
        score += 2 if max(buy_ratio, sell_ratio) >= 0.75 else 1
        return {
            "venue": key[0],
            "symbol": key[1],
            "event": direction,
            "price": latest.price,
            "move_1m": move_1m,
            "move_3m": move_3m,
            "volume_ratio": volume_ratio,
            "buy_ratio": buy_ratio,
            "sell_ratio": sell_ratio,
            "score": min(score, 8),
            "timestamp": now,
        }



OUTCOME_STATE_FILE = os.getenv("ASTRA_OUTCOME_STATE_FILE", "astra_live_outcomes.json")
OUTCOME_CHECKPOINTS = (300, 900, 1800)
OUTCOME_SUCCESS_PCT = float(os.getenv("ASTRA_OUTCOME_SUCCESS_PCT", "5.0"))
OUTCOME_FAILURE_PCT = float(os.getenv("ASTRA_OUTCOME_FAILURE_PCT", "2.0"))


class OutcomeTracker:
    """Tracks every live alert and reports follow-through at 5/15/30 minutes."""

    def __init__(self, path=OUTCOME_STATE_FILE):
        self.path = path
        self.pending = []
        self.completed = []
        self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                state = json.load(handle)
            self.pending = state.get("pending", [])
            self.completed = state.get("completed", [])[-500:]
        except FileNotFoundError:
            pass
        except Exception:
            log.exception("Could not load outcome state; starting with empty tracker")

    def _save(self):
        temporary = self.path + ".tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(
                    {"pending": self.pending, "completed": self.completed[-500:]},
                    handle, ensure_ascii=False,
                )
            os.replace(temporary, self.path)
        except Exception:
            log.exception("Could not persist outcome state")

    def register(self, event):
        record = {
            "id": "%s:%s:%s" % (event["venue"], event["symbol"], int(event["timestamp"])),
            "venue": event["venue"],
            "symbol": event["symbol"],
            "direction": event["event"],
            "entry_price": event["price"],
            "started_at": event["timestamp"],
            "last_price": event["price"],
            "max_favorable_pct": 0.0,
            "max_adverse_pct": 0.0,
            "reported": [],
        }
        self.pending.append(record)
        self._save()
        return record

    def on_trade(self, venue, symbol, price, now=None):
        now = now or time.time()
        reports = []
        remaining = []
        for record in self.pending:
            if record["venue"] != venue or record["symbol"] != symbol:
                remaining.append(record)
                continue
            entry = float(record["entry_price"])
            if entry <= 0 or price <= 0:
                remaining.append(record)
                continue
            raw_move = (price / entry - 1.0) * 100.0
            signed_move = raw_move if record["direction"] == "PUMP" else -raw_move
            record["last_price"] = price
            record["max_favorable_pct"] = max(record["max_favorable_pct"], signed_move)
            record["max_adverse_pct"] = max(record["max_adverse_pct"], -signed_move)

            age = now - float(record["started_at"])
            for checkpoint in OUTCOME_CHECKPOINTS:
                if age >= checkpoint and checkpoint not in record["reported"]:
                    if signed_move >= OUTCOME_SUCCESS_PCT:
                        verdict = "SUCCESS"
                    elif signed_move <= -OUTCOME_FAILURE_PCT:
                        verdict = "FAILURE"
                    else:
                        verdict = "NO_CLEAR_FOLLOW_THROUGH"
                    reports.append({
                        "venue": venue,
                        "symbol": symbol,
                        "direction": record["direction"],
                        "checkpoint_min": checkpoint // 60,
                        "verdict": verdict,
                        "change_pct": raw_move,
                        "favorable_pct": record["max_favorable_pct"],
                        "adverse_pct": record["max_adverse_pct"],
                        "entry_price": entry,
                        "last_price": price,
                    })
                    record["reported"].append(checkpoint)
            if len(record["reported"]) == len(OUTCOME_CHECKPOINTS):
                self.completed.append(record)
            else:
                remaining.append(record)
        self.pending = remaining
        if reports:
            self._save()
        return reports


async def outcome_watch_loop(tracker):
    """Emit due reports even when a market goes quiet after the initial alert."""
    while True:
        await asyncio.sleep(10)
        now = time.time()
        pairs = {
            (record["venue"], record["symbol"], float(record["last_price"]))
            for record in tracker.pending
        }
        for venue, symbol, last_price in pairs:
            reports = tracker.on_trade(venue, symbol, last_price, now)
            for report in reports:
                await asyncio.to_thread(send_telegram, format_outcome(report))


def format_outcome(report):
    labels = {
        "SUCCESS": "موفق: حرکت حداقل ۵٪ در جهت هشدار",
        "FAILURE": "ناموفق: حرکت حداقل ۲٪ خلاف جهت هشدار",
        "NO_CLEAR_FOLLOW_THROUGH": "حرکت واضح تأیید نشد",
    }
    return (
        "ASTRA | LIVE EVENT RESULT\n"
        "Market: %s (%s)\nDirection: %s\nAfter: %d minutes\n"
        "Result: %s\nPrice change from alert: %+.2f%%\n"
        "Max move in alert direction: %.2f%%\n"
        "Max move against alert: %.2f%%\n"
        "Entry: %.10g | Last: %.10g\n"
        "Note: observed price outcome, not a trade P/L."
    ) % (
        report["symbol"], report["venue"], report["direction"],
        report["checkpoint_min"], labels[report["verdict"]],
        report["change_pct"], report["favorable_pct"],
        report["adverse_pct"], report["entry_price"], report["last_price"],
    )

def send_telegram(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.warning("Telegram secrets missing; alert printed only")
        return False
    url = "https://api.telegram.org/bot%s/sendMessage" % token
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    request = urllib.request.Request(url, data=body)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode())
        return bool(payload.get("ok"))
    except Exception:
        log.exception("Telegram delivery failed")
        return False


async def publish(detector, tracker, venue, symbol, ts, price, notional, is_sell):
    event_time = (ts / 1000.0) if ts else time.time()
    reports = tracker.on_trade(venue, symbol, price, event_time)
    for report in reports:
        await asyncio.to_thread(send_telegram, format_outcome(report))
    event = detector.add_trade(venue, symbol, ts, price, notional, is_sell)
    if not event:
        return
    label = "PUMP" if event["event"] == "PUMP" else "DUMP"
    message = (
        "ASTRA | LIVE %s EARLY WATCH\n"
        "Venue: %s\nMarket: %s\nDirection: %s\n"
        "Price: %.10g\n1m change: %+.2f%%\n3m change: %+.2f%%\n"
        "1m volume vs baseline: %.2fx\nAggressive buy: %.0f%% | sell: %.0f%%\n"
        "Flow score: %d/8\n"
        "Source: live public trade flow\n"
        "Warning: early anomaly only; wait for price-action/SMC confirmation. No auto-trading."
    ) % (
        label, event["venue"], event["symbol"], event["event"], event["price"],
        event["move_1m"], event["move_3m"], event["volume_ratio"],
        event["buy_ratio"] * 100, event["sell_ratio"] * 100, event["score"],
    )
    log.warning("%s", message.replace("\n", " | "))
    tracker.register(event)
    await asyncio.to_thread(send_telegram, message)


def discover_symbols():
    """Load active liquid USDT perpetuals independently per venue."""
    found = {"WEEX": [], "BINANCE": []}
    for venue, factory in (
        ("WEEX", lambda: ccxt.weex({"enableRateLimit": True, "timeout": 20000, "options": {"defaultType": "swap"}})),
        ("BINANCE", lambda: ccxt.binanceusdm({"enableRateLimit": True, "timeout": 20000})),
    ):
        exchange = factory()
        try:
            markets = exchange.load_markets()
            tickers = exchange.fetch_tickers()
            ranked = []
            for symbol, market in markets.items():
                if not market.get("active", True) or not market.get("swap"):
                    continue
                if market.get("quote") != "USDT" or market.get("settle") not in (None, "USDT"):
                    continue
                ticker = tickers.get(symbol) or {}
                volume = float(ticker.get("quoteVolume") or 0)
                market_id = str(market.get("id") or "").upper()
                if market_id and volume > 0:
                    ranked.append((volume, market_id))
            ranked.sort(reverse=True)
            found[venue] = [symbol for _, symbol in ranked[:MAX_SYMBOLS]]
            log.info("%s universe loaded: %d symbols", venue, len(found[venue]))
        except Exception:
            log.exception("%s market discovery failed; other venue continues", venue)
        finally:
            try:
                exchange.close()
            except Exception:
                pass
    return found


async def run_weex(symbols, detector, tracker):
    if not symbols:
        log.warning("WEEX symbol list empty")
        return
    params = [symbol + "@trade" for symbol in symbols]
    # WEEX documents a maximum of 100 channels per connection.
    for offset in range(0, len(params), 80):
        chunk = params[offset:offset + 80]
        asyncio.create_task(weex_connection(chunk, detector, tracker))


async def weex_connection(channels, detector, tracker):
    delay = 2
    while True:
        try:
            async with websockets.connect(
                WEEX_WS, extra_headers={"User-Agent": "Astra-Trader-Live/1.0"},
                ping_interval=20, ping_timeout=20, close_timeout=10,
                max_size=2**20,
            ) as ws:
                await ws.send(json.dumps({"method": "SUBSCRIBE", "params": channels, "id": 1}))
                log.info("WEEX connected; subscribed channels=%d", len(channels))
                delay = 2
                async for raw in ws:
                    data = json.loads(raw)
                    if data.get("event") == "ping" or data.get("type") == "ping":
                        await ws.send(json.dumps({"method": "PONG", "id": 1}))
                        continue
                    if data.get("e") != "trade":
                        continue
                    symbol = str(data.get("s") or "")
                    for trade in data.get("d") or []:
                        await publish(
                            detector, tracker, "WEEX", symbol, trade.get("T") or data.get("E"),
                            float(trade.get("p") or 0), float(trade.get("v") or 0),
                            bool(trade.get("m")),
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("WEEX stream disconnected; reconnecting in %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


async def run_binance(symbols, detector, tracker):
    if not symbols:
        log.warning("Binance symbol list empty; WEEX watcher remains active")
        return
    streams = "/".join(symbol.lower() + "@aggTrade" for symbol in symbols)
    url = BINANCE_WS + "?streams=" + streams
    delay = 2
    while True:
        try:
            async with websockets.connect(
                url, ping_interval=150, ping_timeout=30, close_timeout=10,
                max_size=2**20,
            ) as ws:
                log.info("Binance USD-M connected; symbols=%d", len(symbols))
                delay = 2
                async for raw in ws:
                    packet = json.loads(raw)
                    data = packet.get("data", packet)
                    if data.get("e") != "aggTrade":
                        continue
                    # Binance m=true means buyer was maker: taker was selling.
                    await publish(
                        detector, tracker, "BINANCE", str(data.get("s") or ""),
                        data.get("T") or data.get("E"),
                        float(data.get("p") or 0),
                        float(data.get("p") or 0) * float(data.get("q") or 0),
                        bool(data.get("m")),
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Binance stream disconnected; reconnecting in %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


async def main():
    detector = FlowDetector()
    tracker = OutcomeTracker()
    universes = await asyncio.to_thread(discover_symbols)
    tasks = [
        asyncio.create_task(run_weex(universes["WEEX"], detector, tracker)),
        asyncio.create_task(run_binance(universes["BINANCE"], detector, tracker)),
        asyncio.create_task(outcome_watch_loop(tracker)),
    ]
    log.info("Astra live-flow worker started; alerts only, no order endpoints.")
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Astra live-flow worker stopped by operator")
