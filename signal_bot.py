"""Astra signal scanner. Public market data only; never places exchange orders."""
import json
import os
import time
from datetime import datetime, timezone

import ccxt
import pandas as pd

from strategies import analyze_market
from entry_quality import evaluate_entry_quality
from signal_journal import (
    active_symbols, mark_notification_sent, pending_notifications,
    record_signal, update_outcomes, summary,
)
from intelligence_scanner import scan_alpha, load_verified_events
from alpha_watch_journal import record_alpha_alert, evaluate_alpha
from market_watch import analyze_market_watch
from market_watch_journal import record_watch, evaluate_watches
from telegram_notifier import (
    send_signal, send_signal_update, send_alpha_alert, send_market_alert,
    send_text, send_market_brief, send_listing_alert, send_market_outcome, send_alpha_outcome,
)
from news_scanner import market_brief
from listing_scanner import fetch_listing_announcements, is_recent_listing

QUOTE=os.getenv("ASTRA_QUOTE","USDT")
MAX_SYMBOLS=int(os.getenv("ASTRA_MAX_SYMBOLS","200"))
MIN_QUOTE_VOLUME=float(os.getenv("ASTRA_MIN_QUOTE_VOLUME","100000"))
REJECTION_COUNTS={}
TIMEFRAMES=("5m","15m","1h","4h")
CANDLE_LIMIT=260


def exchange_client():
    return ccxt.weex({"enableRateLimit":True,"timeout":25000,"options":{"defaultType":"swap"}})


def get_universe(exchange):
    markets=exchange.load_markets()
    tickers=exchange.fetch_tickers()
    rows=[]
    for symbol,market in markets.items():
        if not (market.get("active") and market.get("swap") and market.get("linear")
                and market.get("settle")==QUOTE): continue
        ticker=tickers.get(symbol) or {}
        try: volume=float(ticker.get("quoteVolume") or 0)
        except (TypeError,ValueError): volume=0
        if volume>=MIN_QUOTE_VOLUME: rows.append((symbol,volume))
    rows.sort(key=lambda row:row[1],reverse=True)
    selected=[symbol for symbol,_ in rows[:MAX_SYMBOLS]]
    # BTC is the market-wide reference and must remain monitored even if
    # its ticker is temporarily absent or its volume filter changes.
    btc_symbols=[
        symbol for symbol,market in markets.items()
        if market.get("active") and market.get("swap") and market.get("linear")
        and market.get("settle")==QUOTE and market.get("base")=="BTC"
    ]
    for btc_symbol in btc_symbols:
        if btc_symbol not in selected:
            selected.insert(0,btc_symbol)
    return selected


def candles_df(exchange,symbol,timeframe):
    raw=exchange.fetch_ohlcv(symbol,timeframe=timeframe,limit=CANDLE_LIMIT)
    if not raw or len(raw)<212: return None,raw or []
    closed=raw[:-1]
    frame=pd.DataFrame(closed,columns=["timestamp","open","high","low","close","volume"])
    for col in ("open","high","low","close","volume"):
        frame[col]=pd.to_numeric(frame[col],errors="coerce")
    frame=frame.dropna()
    return (frame if len(frame)>=210 else None),closed



def structure_trade_levels(raw_candles, side, entry):
    """Build SL/TP from confirmed recent swing structure, never from an R:R target."""
    if not raw_candles or len(raw_candles) < 30:
        return None
    frame = pd.DataFrame(raw_candles, columns=[
        "timestamp", "open", "high", "low", "close", "volume"
    ]).tail(140).reset_index(drop=True)
    for column in ("high", "low", "close"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["high", "low", "close"]).reset_index(drop=True)
    if len(frame) < 30:
        return None

    # Use True Range (including gaps), not candle high-low alone.
    previous_close = frame["close"].shift(1)
    true_range = pd.concat([
        frame["high"] - frame["low"],
        (frame["high"] - previous_close).abs(),
        (frame["low"] - previous_close).abs(),
    ], axis=1).max(axis=1)
    atr = float(true_range.tail(14).mean())
    if not pd.notna(atr) or atr <= 0:
        return None
    # Keep the stop beyond structure with a volatility-aware buffer.
    pad = max(atr * 0.25, entry * 0.0005)
    min_target_gap = max(atr * 0.25, entry * 0.001)

    swing_highs, swing_lows = [], []
    # A pivot is used only after three candles have closed to its right.
    for i in range(3, len(frame) - 3):
        high = float(frame.at[i, "high"])
        low = float(frame.at[i, "low"])
        if high >= float(frame["high"].iloc[i-3:i+4].max()):
            if high > entry + min_target_gap:
                swing_highs.append(high)
        if low <= float(frame["low"].iloc[i-3:i+4].min()):
            if low < entry - pad:
                swing_lows.append(low)

    def merge_levels(values, tolerance):
        merged = []
        for value in sorted(values):
            if not merged or abs(value - merged[-1][-1]) > tolerance:
                merged.append([value])
            else:
                merged[-1].append(value)
        return [sum(group) / len(group) for group in merged]

    if side == "BUY":
        supports = [x for x in swing_lows if x < entry]
        targets = merge_levels(swing_highs, max(entry * 0.0015, atr * 0.12))
        targets = sorted(x for x in targets if x > entry + min_target_gap)
        if not supports or not targets:
            return None
        stop = max(supports) - pad
    else:
        resistances = [x for x in swing_highs if x > entry]
        targets = merge_levels(swing_lows, max(entry * 0.0015, atr * 0.12))
        targets = sorted((x for x in targets if x < entry - min_target_gap), reverse=True)
        if not resistances or not targets:
            return None
        stop = min(resistances) + pad

    if (side == "BUY" and not stop < entry) or (side == "SELL" and not stop > entry):
        return None
    stop_distance_atr = abs(entry - stop) / atr
    # Reject stops that sit inside normal market noise or are so wide that
    # the structure is no longer a sensible entry. Never pull a stop inward
    # just to manufacture a smaller risk number.
    min_stop_atr = float(os.getenv("ASTRA_MIN_STOP_ATR", "0.60"))
    max_stop_atr = float(os.getenv("ASTRA_MAX_STOP_ATR", "2.50"))
    if not min_stop_atr <= stop_distance_atr <= max_stop_atr:
        return None
    # Targets are actual recent swing levels; do not invent ATR-projection targets.
    return {
        "stop_loss": float(stop),
        "targets": [float(x) for x in targets[:4]],
        "atr": atr,
        "stop_distance_atr": round(float(stop_distance_atr), 3),
        "stop_basis": "confirmed_recent_swing_plus_true_range_buffer",
        "target_basis": "confirmed_recent_swing_levels",
    }


def higher_timeframe_supports(side, analysis):
    """Use higher-timeframe trend/structure as context, not a fresh candle signal vote."""
    if side not in ("BUY", "SELL") or not isinstance(analysis, dict):
        return False
    trend = "BULLISH" if side == "BUY" else "BEARISH"
    return (
        analysis.get("signal") == side
        or analysis.get("trend") == trend
        or analysis.get("market_structure") == trend
    )


def higher_timeframe_opposes(side, analysis):
    """Count a higher timeframe as opposing only when its signal and context oppose."""
    if side not in ("BUY", "SELL") or not isinstance(analysis, dict):
        return False
    opposite = "SELL" if side == "BUY" else "BUY"
    matching_trend = "BULLISH" if side == "BUY" else "BEARISH"
    return (
        analysis.get("signal") == opposite
        and analysis.get("trend") != matching_trend
        and analysis.get("market_structure") != matching_trend
    )


def timeframe_alignment_ok(side, fast, primary, higher_1h, higher_4h):
    """Require 5m/15m triggers plus directional context from 1h or 4h."""
    if side not in ("BUY", "SELL"):
        return False
    return (
        primary == side
        and fast == side
        and (
            higher_timeframe_supports(side, higher_1h)
            or higher_timeframe_supports(side, higher_4h)
        )
    )


def entry_quality_ok(side, analyses):
    """Demand aligned 5m/15m direction, meaningful SMC/price-action evidence and strength."""
    if side not in ("BUY", "SELL"):
        return False
    primary = analyses.get("15m", {})
    fast = analyses.get("5m", {})
    higher_1h = analyses.get("1h", {})
    higher_4h = analyses.get("4h", {})
    opposite = "SELL" if side == "BUY" else "BUY"

    if primary.get("signal") != side or fast.get("signal") != side:
        return False
    # 1h/4h provide top-down context. One opposing timeframe is allowed
    # as a caution; if both oppose, there is no higher-timeframe support.
    higher_analyses = (higher_1h, higher_4h)
    opposing_higher = sum(higher_timeframe_opposes(side, item) for item in higher_analyses)
    higher_support = sum(higher_timeframe_supports(side, item) for item in higher_analyses)
    # A higher timeframe confirms through trend/structure context; it need not
    # print a new BUY/SELL event on its latest candle.
    if higher_support == 0:
        return False

    # Reject chasing after an extended 15m move.
    base_warnings = " ".join(str(x) for x in primary.get("warnings", [])).lower()
    if "overbought; avoid chasing" in base_warnings or "oversold; avoid chasing" in base_warnings:
        return False

    primary_score = int(primary.get("score", 0) or 0)
    fast_score = int(fast.get("score", 0) or 0)
    directional_score = primary_score + fast_score
    min_total = int(os.getenv("ASTRA_MIN_SIGNAL_SCORE", "7"))
    min_primary = int(os.getenv("ASTRA_MIN_15M_SCORE", "5"))
    min_fast = int(os.getenv("ASTRA_MIN_5M_SCORE", "3"))
    if primary_score < min_primary or fast_score < min_fast or directional_score < min_total:
        return False
    if opposing_higher == 2 and (
        primary_score < 8 or fast_score < 4 or directional_score < 12
    ):
        return False

    # At least one structural/liquidity event and one clear candle confirmation
    # must appear in the 15m reasons; indicators alone cannot authorize an entry.
    reasons = " ".join(str(x) for x in primary.get("reasons", [])).lower()
    structure_terms = (
        "break of structure", "change of character", "liquidity sweep",
        "order block", "fair value gap"
    )
    price_action_terms = (
        "engulfing price action", "rejection candle", "displacement",
        "momentum breakout price action", "inside-bar breakout price action"
    )
    has_structure = any(term in reasons for term in structure_terms)
    has_price_action = any(term in reasons for term in price_action_terms)
    if not (has_structure and has_price_action):
        return False

    return True

def build_signal(exchange,symbol):
    analyses={}; cache={}; frames={}
    def reject(reason):
        reason=str(reason)
        REJECTION_COUNTS[reason]=REJECTION_COUNTS.get(reason,0)+1
        return None,cache
    for timeframe in TIMEFRAMES:
        frame,raw=candles_df(exchange,symbol,timeframe)
        cache[timeframe]=raw
        frames[timeframe]=frame
        analyses[timeframe]=analyze_market(frame) if frame is not None else {
            "signal":"WAIT","warnings":["insufficient closed candles"]}

    buy_votes=sum(1 for x in analyses.values() if x.get("signal")=="BUY")
    sell_votes=sum(1 for x in analyses.values() if x.get("signal")=="SELL")
    primary=analyses["15m"].get("signal")
    fast=analyses["5m"].get("signal")
    higher_1h=analyses["1h"].get("signal")
    higher_4h=analyses["4h"].get("signal")

    # Require a live 5m trigger aligned with the 15m setup; 1h/4h opposition vetoes entry.
    side=primary
    if not timeframe_alignment_ok(side, fast, primary, analyses["1h"], analyses["4h"]):
        return reject("timeframe_alignment_or_higher_context")
    if not entry_quality_ok(side, analyses):
        primary_score=int(analyses["15m"].get("score",0) or 0)
        fast_score=int(analyses["5m"].get("score",0) or 0)
        reasons=" ".join(str(x) for x in analyses["15m"].get("reasons",[])).lower()
        warnings=" ".join(str(x) for x in analyses["15m"].get("warnings",[])).lower()
        if "overbought; avoid chasing" in warnings or "oversold; avoid chasing" in warnings:
            reason="extended_15m_momentum"
        elif primary_score < int(os.getenv("ASTRA_MIN_15M_SCORE","5")):
            reason="15m_score_below_threshold"
        elif fast_score < int(os.getenv("ASTRA_MIN_5M_SCORE","3")):
            reason="5m_score_below_threshold"
        elif primary_score+fast_score < int(os.getenv("ASTRA_MIN_SIGNAL_SCORE","7")):
            reason="combined_score_below_threshold"
        elif sum(analyses[tf].get("signal") == ("SELL" if side == "BUY" else "BUY") for tf in ("1h","4h")) == 2 and (primary_score < 8 or fast_score < 4 or primary_score+fast_score < 12):
            reason="both_higher_timeframes_opposing_weak_reversal"
        elif not any(term in reasons for term in ("break of structure","change of character","liquidity sweep","order block","fair value gap")):
            reason="missing_structure_or_liquidity_evidence"
        else:
            reason="missing_price_action_confirmation"
        return reject(reason)

    base=analyses["15m"]
    # The 15m candle defines the setup, but the 5m confirmed candle supplies
    # the executable reference price so the published entry is not stale.
    try:
        entry=float(analyses["5m"].get("price"))
    except (TypeError,ValueError):
        return reject("invalid_5m_entry_price")
    if not pd.notna(entry) or entry <= 0:
        return reject("invalid_5m_entry_price")

    # Do not chase an extended 5m trigger. Require a directional rejection
    # near EMA20 (or a reclaimed recent breakout level) before publishing.
    entry_check = evaluate_entry_quality(cache["5m"], side)
    if not entry_check["ok"]:
        return reject(entry_check["reason"])

    plan=structure_trade_levels(cache["15m"],side,entry)
    if not plan:
        return reject("no_valid_swing_structure_or_stop_distance")
    stop=float(plan["stop_loss"])
    levels=plan["targets"]
    if (side=="BUY" and not stop<entry) or (side=="SELL" and not stop>entry):
        return reject("invalid_stop_side")

    risk=abs(entry-stop)
    if risk<=0 or not levels:
        return reject("missing_targets_or_invalid_risk")

    # Keep only structure/liquidity targets that offer at least the configured
    # reward multiple. Do not publish weak 1:0.x setups or a single-target plan.
    min_rr=float(os.getenv("ASTRA_MIN_RISK_REWARD","2.0"))
    qualified_levels=[
        target for target in levels
        if abs(float(target)-entry)/risk >= min_rr
    ]
    if len(qualified_levels)<2:
        return reject("fewer_than_two_targets_meet_minimum_rr")
    levels=qualified_levels[:4]
    rr=abs(levels[0]-entry)/risk

    signal_ms=int(cache["15m"][-1][0])
    monitor_start_ms=signal_ms+15*60*1000-1
    reasons=["5m retest confirmed; EMA20 extension {:.2f} ATR".format(entry_check["extension_atr"])]; warnings=[]
    opposite = "SELL" if side == "BUY" else "BUY"
    h1_support = higher_timeframe_supports(side, analyses["1h"])
    h4_support = higher_timeframe_supports(side, analyses["4h"])
    h1_opposes = higher_timeframe_opposes(side, analyses["1h"])
    h4_opposes = higher_timeframe_opposes(side, analyses["4h"])
    if h1_opposes and h4_opposes:
        warnings.append("Both 1h and 4h context oppose this reversal setup; confidence is reduced")
    elif h1_opposes or h4_opposes:
        warnings.append("One higher timeframe context opposes the setup; confidence is reduced")
    for tf in TIMEFRAMES:
        if analyses[tf].get("signal")==side:
            reasons.extend(["{}: {}".format(tf,r) for r in analyses[tf].get("reasons",[])[:6]])
        warnings.extend(["{}: {}".format(tf,w) for w in analyses[tf].get("warnings",[])[:3]])

    signal={"symbol":symbol,"side":side,"entry_timeframe":"5m","entry":entry,"stop_loss":stop,
        "tp1":levels[0],"tp2":levels[1] if len(levels)>1 else None,
        "tp3":levels[2] if len(levels)>2 else None,"tp4":levels[3] if len(levels)>3 else None,
        "risk_reward_tp1":round(rr,2),
        "score":int(sum(analyses[tf].get("score",0) or 0 for tf in TIMEFRAMES if analyses[tf].get("signal")==side)),
        "higher_timeframe_votes":int(h1_support) + int(h4_support),
        "quality_rank":{
            "4h_confirmation":int(h4_support),
            "1h_confirmation":int(h1_support),
            "directional_score":int(sum(analyses[tf].get("score",0) or 0 for tf in TIMEFRAMES if analyses[tf].get("signal")==side)),
            "tp1_rr":round(rr,2),
        },
        "confidence_label":"PREMIUM_SMC_PRICE_ACTION_MULTI_TF",
        "timeframe_context":{"5m":fast,"15m":primary,"1h":higher_1h,"4h":higher_4h,
                             "1h_context_support":h1_support,"4h_context_support":h4_support},
        "votes":{"buy":buy_votes,"sell":sell_votes},
        "reasons":reasons,
        "warnings":warnings,
        "stop_basis":plan["stop_basis"],
        "stop_distance_atr":plan["stop_distance_atr"],
        "atr":plan["atr"],
        "target_basis":plan["target_basis"],
        "target_note":"Only confirmed swing/liquidity targets with minimum configured R:R are published; at least two targets are required.",
        "entry_quality":entry_check,
        "signal_candle":str(signal_ms),"signal_candle_ms":monitor_start_ms,
        "created_at":datetime.now(timezone.utc).isoformat()}
    return signal,cache

def print_signal(s):
    print("\n"+"="*68)
    print("{}  {}  [{}]".format(s["symbol"],s["side"],s["confidence_label"]))
    print("Entry ({}): {:.10g}".format(s["entry_timeframe"],s["entry"]))
    print("Stop Loss: {:.10g}".format(s["stop_loss"]))
    for n in range(1,5):
        value=s.get("tp{}".format(n))
        if value is not None: print("TP{}: {:.10g}".format(n,value))
    print("TP1 R:R = 1:{:.2f} | BUY votes {} / SELL votes {}".format(
        s["risk_reward_tp1"],s["votes"]["buy"],s["votes"]["sell"]))
    print("Reasons: "+"; ".join(s["reasons"][:8]))
    if s["warnings"]: print("Warnings: "+"; ".join(s["warnings"][:6]))
    print("MANUAL REVIEW ONLY — NO ORDERS SENT.")
    print("="*68)


def deliver_pending_updates():
    """Retry Telegram events until Telegram confirms delivery."""
    for event in pending_notifications():
        if send_signal_update(event):
            mark_notification_sent(event["event_id"])


def main():
    print("ASTRA TRADER AI — SIGNAL MODE — NO LIVE ORDERS",flush=True)
    deliver_pending_updates()
    exchange=exchange_client()
    symbols=get_universe(exchange)
    # Keep monitoring active setups even if their contracts fall out of the volume-ranked universe.
    active_set=set(active_symbols())
    symbols=sorted(set(symbols).union(active_set))
    print("WEEX USDT perpetual markets selected/monitored: {}".format(len(symbols)))
    print("Active signal outcome checks: 1m candles; general market scan: 5m/15m/1h/4h.")
    try:
        brief = market_brief(exchange)
        state_path = "data/market_brief_state.json"
        try:
            with open(state_path, encoding="utf-8") as handle: brief_state = json.load(handle)
        except (OSError, ValueError): brief_state = {}
        now = time.time()
        fingerprint = "{}|{}".format(brief.get("overall"), brief.get("news", {}).get("sentiment"))
        changed = fingerprint != brief_state.get("fingerprint")
        due = now - float(brief_state.get("sent_at", 0) or 0) >= 4 * 60 * 60
        if changed or due:
            if send_market_brief(brief):
                os.makedirs("data", exist_ok=True)
                with open(state_path, "w", encoding="utf-8") as handle:
                    json.dump({"fingerprint": fingerprint, "sent_at": now}, handle)
        print("Market regime: {} | News: {}".format(brief.get("overall"), brief.get("news", {}).get("sentiment")))
    except Exception as error:
        print("Market/news briefing unavailable: {}: {}".format(type(error).__name__, error))
    candidates=[]; found=0; market_alerts=0; market_alert_candidates=[]
    REJECTION_COUNTS.clear()
    market_state_path="data/alerted_market.json"
    try:
        with open(market_state_path,encoding="utf-8") as handle:
            saved_market_state=json.load(handle)
        if isinstance(saved_market_state,dict):
            alerted_market={str(key):float(value) for key,value in saved_market_state.items()}
        else:
            # Migrate the older list of symbol:status:candle keys. Treat
            # previous alerts as recent so the first new scan does not repeat them.
            alerted_market={}
            for old_key in saved_market_state if isinstance(saved_market_state,list) else []:
                parts=str(old_key).rsplit(":",2)
                if len(parts)==3:
                    alerted_market["{}:{}".format(parts[0],parts[1])]=time.time()
    except (OSError,ValueError,TypeError):
        alerted_market={}
    market_alert_cooldown_seconds=4*60*60
    for index,symbol in enumerate(symbols,1):
        print("[{}/{}] {}".format(index,len(symbols),symbol),flush=True)
        try:
            signal,cache=build_signal(exchange,symbol)
            if cache.get("15m"):
                # Active signals get a finer 1m OHLCV check on every 5m scanner run,
                # while broader pump/dump context continues to use closed 15m candles.
                outcome_candles=cache["15m"]
                if symbol in active_set:
                    try:
                        minute_candles=exchange.fetch_ohlcv(symbol,timeframe="1m",limit=100)
                        if minute_candles:
                            outcome_candles=minute_candles[:-1]  # ignore the still-forming minute
                            print("TP/SL monitor: {} checked with {} closed 1m candles".format(
                                symbol,len(outcome_candles)),flush=True)
                    except Exception as monitor_error:
                        print("1m TP/SL monitor fallback for {}: {}: {}".format(
                            symbol,type(monitor_error).__name__,monitor_error))
                events=update_outcomes(symbol,outcome_candles)
                for event in events:
                    if send_signal_update(event):
                        mark_notification_sent(event["event_id"])
                # Verify earlier pump/dump alerts at 1h, 4h and 24h using closed 15m candles.
                for outcome in evaluate_watches(symbol, cache["15m"]):
                    print("PUMP/DUMP OUTCOME: " + json.dumps(outcome, ensure_ascii=False))
                    send_market_outcome(outcome)
                watch=analyze_market_watch(cache["15m"],symbol)
                if watch:
                    # Collect the full-market candidates first; send only the strongest
                    # ranked PUMP/DUMP alerts after every selected market is scanned.
                    key="{}:{}".format(symbol,watch["status"])
                    last_alert=float(alerted_market.get(key,0) or 0)
                    print("MARKET WATCH: "+json.dumps(watch,ensure_ascii=False))
                    if time.time()-last_alert >= market_alert_cooldown_seconds:
                        market_alert_candidates.append(watch)
            else:
                # Expiry checks still run when no candle data is returned.
                events=update_outcomes(symbol,[])
                for event in events:
                    if send_signal_update(event): mark_notification_sent(event["event_id"])
            if signal:
                print_signal(signal)
                # Rank the full-market scan first; the daily cap is applied after all symbols are checked.
                candidates.append(signal)
        except Exception as error:
            print("Analysis error {}: {}: {}".format(symbol,type(error).__name__,error))
        time.sleep(0.15)
    # Rank pump/dump candidates across the entire scan and send only the best five.
    market_alert_candidates.sort(
        key=lambda item: (
            int(item.get("score", 0) or 0),
            max(
                abs(float(item.get("change_15m_pct", 0) or 0)),
                abs(float(item.get("change_1h_pct", 0) or 0)),
                abs(float(item.get("change_4h_pct", 0) or 0)),
                abs(float(item.get("change_24h_pct", 0) or 0)),
            ),
            float(item.get("volume_ratio", 0) or 0),
        ),
        reverse=True,
    )
    max_market_alerts=int(os.getenv("ASTRA_MAX_MARKET_ALERTS_PER_SCAN","5"))
    for watch in market_alert_candidates[:max_market_alerts]:
        key="{}:{}".format(watch["symbol"],watch["status"])
        if send_market_alert(watch):
            alerted_market[key]=time.time()
            market_alerts+=1
            record_watch(watch)

    # Rank premium opportunities first: 4h support, then 1h support,
    # directional score and finally the realistic TP1 reward/risk.
    candidates.sort(
        key=lambda item:(
            int((item.get("quality_rank") or {}).get("4h_confirmation", 0)),
            int((item.get("quality_rank") or {}).get("1h_confirmation", 0)),
            int(item.get("score", 0) or 0),
            float(item.get("risk_reward_tp1", 0) or 0),
        ),
        reverse=True,
    )
    for candidate in candidates:
        # No arbitrary daily quota: every independently qualified premium setup
        # may be sent, while journal duplicate/active-signal safeguards remain.
        if record_signal(candidate):
            found+=1
            send_signal(candidate)
    deliver_pending_updates()
    os.makedirs("data",exist_ok=True)
    with open(market_state_path,"w",encoding="utf-8") as handle: json.dump(alerted_market,handle)
    print("\nNew confirmed signals recorded: {}".format(found))
    print("Signal rejection diagnostics (reason: count):")
    if REJECTION_COUNTS:
        for reason,count in sorted(REJECTION_COUNTS.items(),key=lambda item:item[1],reverse=True):
            print("  {}: {}".format(reason,count))
    else:
        print("  No candidate reached a recorded rejection stage.")
    print("New pump/dump market alerts sent: {}".format(market_alerts))
    try:
        alpha=scan_alpha(limit=5000)
        print("\nBINANCE ALPHA WATCHLIST (screening only)")
        alert_path="data/alerted_alpha.json"
        try:
            with open(alert_path,encoding="utf-8") as handle:
                saved=json.load(handle)
            alerted=saved if isinstance(saved,dict) else {}
        except (OSError,ValueError): alerted={}
        for item in alpha[:15]: print(json.dumps(item,ensure_ascii=False))
        # Evaluate only prices observed after each original alert.
        alpha_outcomes=evaluate_alpha(alpha)
        for outcome in alpha_outcomes:
            print("ALPHA OUTCOME: "+json.dumps(outcome,ensure_ascii=False))
            send_alpha_outcome(outcome)
        now=time.time(); cooldown_seconds=24*60*60
        max_alpha_alerts=int(os.getenv("ASTRA_MAX_ALPHA_ALERTS_PER_SCAN","5"))
        new_alerts=[]
        for item in alpha:
            if item.get("status") != "ALPHA_WATCH": continue
            change=item.get("change_24h_pct"); volume=item.get("volume_24h") or 0; liquidity=item.get("liquidity") or 0
            if change is None or not (3 <= change <= 18): continue
            if volume < 100000 or liquidity < 250000 or item.get("score",0) < 5: continue
            token_key=str(item.get("token_id") or item.get("symbol") or "")
            if not token_key: continue
            key=token_key+":ALPHA_WATCH"; last_sent=float(alerted.get(key,0) or 0)
            if now-last_sent < cooldown_seconds: continue
            if send_alpha_alert(item):
                record_alpha_alert(item, now=now)
                alerted[key]=now; new_alerts.append(key)
                if len(new_alerts) >= max_alpha_alerts: break
        alerted={key:stamp for key,stamp in alerted.items()
                 if isinstance(stamp,(int,float)) and now-stamp < 30*24*60*60}
        os.makedirs("data",exist_ok=True)
        with open(alert_path,"w",encoding="utf-8") as handle: json.dump(alerted,handle)
        print("New Alpha Telegram alerts: {}".format(len(new_alerts)))
    except Exception as error:
        print("Binance Alpha unavailable: {}: {}".format(type(error).__name__,error))
    try:
        listing_state_path="data/alerted_listings.json"
        try:
            with open(listing_state_path,encoding="utf-8") as handle:
                alerted_listings=json.load(handle)
            if not isinstance(alerted_listings,dict): alerted_listings={}
        except (OSError,ValueError): alerted_listings={}
        announcements=fetch_listing_announcements(limit=40); sent=0; now=time.time()
        for item in announcements:
            if not is_recent_listing(item, max_age_days=14, now=now): continue
            key=str(item.get("id") or item.get("url"))
            if not key or key in alerted_listings: continue
            if send_listing_alert(item): alerted_listings[key]=now; sent+=1
            if sent>=5: break
        alerted_listings={key:stamp for key,stamp in alerted_listings.items()
                          if isinstance(stamp,(int,float)) and now-stamp<45*86400}
        os.makedirs("data",exist_ok=True)
        with open(listing_state_path,"w",encoding="utf-8") as handle: json.dump(alerted_listings,handle)
        print("Recent official Binance spot listing announcements: {} | new Telegram alerts: {}".format(
            len([x for x in announcements if is_recent_listing(x,14,now)]),sent))
    except Exception as error:
        print("Binance listing feed unavailable: {}: {}".format(type(error).__name__,error))
    events=load_verified_events()
    print("Verified TGE/unlock watchlist entries: {}".format(len(events)))
    event_state_path="data/alerted_events.json"
    try:
        with open(event_state_path,encoding="utf-8") as handle: alerted_events=set(json.load(handle))
    except (OSError,ValueError): alerted_events=set()
    for event in events:
        print(json.dumps(event,ensure_ascii=False))
        event_key="{}:{}:{}".format(event.get("project"),event.get("event_type"),event.get("event_date_utc"))
        if event_key not in alerted_events:
            message="<b>ASTRA — VERIFIED TOKEN EVENT</b>\nProject: {}\nType: {}\nUTC date: {}\nSource: {}".format(
                event.get("project"),event.get("event_type"),event.get("event_date_utc"),event.get("source_url"))
            if send_text(message): alerted_events.add(event_key)
    os.makedirs("data",exist_ok=True)
    with open(event_state_path,"w",encoding="utf-8") as handle: json.dump(sorted(alerted_events),handle)
    performance=summary()
    print("Journal performance: "+json.dumps(performance))
    rate=performance.get("win_rate_pct")
    print("WIN RATE (TP1): {} | TP1 wins: {} | SL before TP1: {} | resolved: {}".format(
        "{}%".format(rate) if rate is not None else "N/A (no resolved signals)",
        performance.get("tp1_wins",0), performance.get("sl_before_tp1",0),
        performance.get("resolved_for_win_rate",0)))
    print("Scan complete. No exchange orders were placed.")

if __name__=="__main__": main()
