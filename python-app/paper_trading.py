"""
paper_trading.py
────────────────
Simulated (paper) trading engine for XAUUSD with full risk management.

Runs the full strategy on live market data without risking real money.
Every trade is sized by the risk engine (`risk_engine.py`) using a fixed
percentage of account balance, and protection rules can pause trading
when daily drawdown, losing streak, or daily trade limits are hit.

State is stored in:
    trades/paper_trades.json   — open/closed trades + running P&L
    trades/risk_state.json     — daily risk counters (auto-resets at UTC midnight)

Run manually or via cron:
    python paper_trading.py

What it does each run:
  1. Check trading session (London / New York)
  2. Check the economic news calendar
  3. Check the risk engine protection status
  4. Download market data & calculate indicators
  5. Update open trades (check TP / SL)
  6. Look for a new signal — open a sized trade if one is found
  7. Send Telegram updates with risk + lot size + protection info
  8. Save state to disk
"""

import json
import os
from datetime import datetime, timezone

from config import (
    PAPER_TRADES_FILE,
    PIP_VALUE_PER_LOT,
    PAPER_STARTING_BALANCE,
    EMA_FAST,
    EMA_SLOW,
)
from indicators import current_rsi, current_ema, current_atr
from market_data import fetch_live_data
from mt5_connector import get_account_info
from news_filter import check_news_filter
from risk_engine import (
    load_risk_state,
    save_risk_state,
    calculate_lot_size,
    check_protection,
    record_trade_opened,
    record_trade_closed,
    format_block as risk_block,
)
from risk_management import get_session, compute_sl_tp
from telegram_bot import send_message
from regime import detect_regime
from debug_log import build_snapshot, log_snapshot, build_telegram_debug_block
from trade_score import score_trade_setup, score_telegram_line
from execution_control import evaluate_execution, record_decision, exec_telegram_line
from config import RSI_OVERSOLD, RSI_OVERBOUGHT
from strategies import StrategyContext
import strategy_manager
import cooldown_manager


# ── Paper-trade state helpers ────────────────────────────────────────────────

def load_state() -> dict:
    """Load paper trading state from disk, or return a fresh state."""
    defaults = {
        "open_trades":   [],
        "closed_trades": [],
        "wins":          0,
        "losses":        0,
        "total_pnl":     0.0,   # in price points (for display)
        "total_pnl_usd": 0.0,   # in dollars (for risk management)
    }
    if os.path.isfile(PAPER_TRADES_FILE):
        with open(PAPER_TRADES_FILE) as f:
            state = json.load(f)
        # Back-fill any keys missing from older state files so the rest of the
        # code can assume every field exists.
        for k, v in defaults.items():
            state.setdefault(k, v)
        return state
    return defaults


def save_state(state: dict) -> None:
    """Persist paper trading state to disk."""
    with open(PAPER_TRADES_FILE, "w") as f:
        json.dump(state, f, indent=2)


# ── Trade management ─────────────────────────────────────────────────────────

def check_open_trades(
    state: dict, risk_state: dict, current_price: float, timestamp: str,
    strategy_state: dict | None = None,
    cooldown_state: dict | None = None,
) -> None:
    """
    Evaluate each open trade against the current price.
    Closes trades that have hit TP or SL, updates running statistics,
    feeds the result back into the risk engine, and sends a Telegram alert.
    Also notifies the cooldown manager of each outcome so the consecutive-loss
    counter stays up to date.
    """
    still_open = []

    for trade in state["open_trades"]:
        direction   = trade["signal"]
        entry       = trade["entry_price"]
        stop_loss   = trade["stop_loss"]
        take_profit = trade["take_profit"]
        lot         = trade.get("lot", 0.01)
        trade_id    = trade["id"]

        hit_tp = hit_sl = False
        if direction == "BUY":
            hit_tp = current_price >= take_profit
            hit_sl = current_price <= stop_loss
        elif direction == "SELL":
            hit_tp = current_price <= take_profit
            hit_sl = current_price >= stop_loss

        if not (hit_tp or hit_sl):
            still_open.append(trade)
            continue

        close_px  = take_profit if hit_tp else stop_loss
        pnl_pts   = round(
            (close_px - entry) if direction == "BUY" else (entry - close_px), 2
        )
        pnl_usd   = round(pnl_pts * PIP_VALUE_PER_LOT * lot, 2)
        result    = "WIN" if hit_tp else "LOSS"

        # Update overall statistics
        if hit_tp:
            state["wins"] += 1
        else:
            state["losses"] += 1
        state["total_pnl"]     = round(state["total_pnl"]     + pnl_pts, 2)
        state["total_pnl_usd"] = round(state["total_pnl_usd"] + pnl_usd, 2)

        # Update the risk engine (drives drawdown, streak, etc.)
        record_trade_closed(risk_state, pnl_usd)

        # Update the multi-strategy manager so the strategy that opened
        # this trade gets credit (or blame) for the outcome.
        strat_name = trade.get("strategy")
        if strat_name and strategy_state is not None:
            strategy_manager.record_trade_result(
                strategy_state, strat_name, "W" if hit_tp else "L", pnl_usd,
            )

        # Notify the cooldown manager so global consecutive losses are tracked.
        # A WIN resets the streak; a LOSS may trigger a cooldown.
        if cooldown_state is not None:
            cooldown_manager.record_trade_closed(cooldown_state, result)

        closed_trade = {
            **trade,
            "close_price": close_px,
            "pnl_points":  pnl_pts,
            "pnl_usd":     pnl_usd,
            "result":      result,
            "closed_at":   timestamp,
        }
        state["closed_trades"].append(closed_trade)

        total_closed = state["wins"] + state["losses"]
        win_rate     = round(state["wins"] / total_closed * 100, 1) if total_closed else 0
        pnl_icon     = "🟢" if state["total_pnl_usd"] >= 0 else "🔴"

        msg = (
            f"{'✅ TRADE CLOSED — WIN' if hit_tp else '❌ TRADE CLOSED — LOSS'}\n\n"
            f"🆔 Trade ID:    #{trade_id}\n"
            f"📌 Direction:   {direction}\n"
            f"💰 Entry:       {entry}\n"
            f"🏁 Close Price: {close_px}\n"
            f"📦 Lot Size:    {lot}\n"
            f"{'🎯 TP Hit' if hit_tp else '🛑 SL Hit'}\n"
            f"{'🟢' if pnl_usd >= 0 else '🔴'} P&L: "
            f"{'+' if pnl_usd >= 0 else ''}{pnl_usd} USD "
            f"({'+' if pnl_pts >= 0 else ''}{pnl_pts} pts)\n\n"
            f"{risk_block(risk_state)}\n\n"
            f"── Running Statistics ──\n"
            f"📈 Closed Trades: {total_closed}\n"
            f"✅ Wins:          {state['wins']}\n"
            f"❌ Losses:        {state['losses']}\n"
            f"🎯 Win Rate:      {win_rate}%\n"
            f"{pnl_icon} Total P&L:    ${state['total_pnl_usd']}"
        )
        print(msg)
        send_message(msg)

    state["open_trades"] = still_open


def open_new_trade(
    state: dict,
    risk_state: dict,
    lot_info: dict,
    signal: str,
    price: float,
    stop_loss: float,
    take_profit: float,
    session: str,
    timestamp: str,
    regime_info: dict | None = None,
    score_result: dict | None = None,
    exec_decision: dict | None = None,
    selection: dict | None = None,
) -> None:
    """Record a new paper trade and send a Telegram alert with risk info."""
    trade_id = len(state["closed_trades"]) + len(state["open_trades"]) + 1

    trade = {
        "id":           trade_id,
        "signal":       signal,
        "entry_price":  price,
        "stop_loss":    stop_loss,
        "take_profit":  take_profit,
        "lot":          lot_info["lot"],
        "risk_usd":     lot_info["risk_amount"],
        "session":      session,
        "opened_at":    timestamp,
        # Market regime captured at trade-open time.
        "regime":       regime_info.get("regime")     if regime_info else None,
        "volatility":   regime_info.get("volatility") if regime_info else None,
        "regime_label": regime_info.get("label")      if regime_info else None,
        # Trade quality score captured at trade-open time.
        "score":        score_result.get("score")     if score_result else None,
        "score_grade":  score_result.get("grade")     if score_result else None,
        "score_label":  score_result.get("label")     if score_result else None,
        # Strategy that produced this trade (used to attribute the result later).
        "strategy":      selection.get("name")         if selection else None,
        "strategy_label": selection.get("display_name") if selection else None,
    }
    regime_label = trade.get("regime_label", "")

    state["open_trades"].append(trade)
    record_trade_opened(risk_state)

    direction_icon = "🟢" if signal == "BUY" else "🔴"
    total_closed   = state["wins"] + state["losses"]
    win_rate       = round(state["wins"] / total_closed * 100, 1) if total_closed else 0
    pnl_icon       = "🟢" if state["total_pnl_usd"] >= 0 else "🔴"

    regime_line   = f"🌐 Regime:      {regime_label}\n" if regime_label else ""
    score_line    = f"{score_telegram_line(score_result)}\n" if score_result else ""
    exec_line     = f"{exec_telegram_line(exec_decision)}\n" if exec_decision else ""
    strategy_line = f"🧠 Strategy:    {selection['display_name']}\n" if selection and selection.get("display_name") else ""

    msg = (
        f"{direction_icon} TRADE OPENED — {signal} XAUUSD\n\n"
        f"🆔 Trade ID:    #{trade_id}\n"
        f"💰 Entry:       {price}\n"
        f"🛑 Stop Loss:   {stop_loss}\n"
        f"🎯 Take Profit: {take_profit}\n"
        f"🕐 Session:     {session}\n"
        f"{strategy_line}"
        f"{regime_line}"
        f"{score_line}"
        f"{exec_line}"
        f"⏰ Time:        {timestamp}\n\n"
        f"{risk_block(risk_state, lot_info)}\n\n"
        f"── Running Statistics ──\n"
        f"📂 Open Trades:   {len(state['open_trades'])}\n"
        f"📈 Closed Trades: {total_closed}\n"
        f"✅ Wins:          {state['wins']}\n"
        f"❌ Losses:        {state['losses']}\n"
        f"🎯 Win Rate:      {win_rate}%\n"
        f"{pnl_icon} Total P&L:    ${state['total_pnl_usd']}"
    )
    print(msg)
    send_message(msg)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 1. Session check
    session_label, session_active = get_session()
    print(f"Session: {session_label}")
    if not session_active:
        print("Outside active trading session. Exiting.")
        log_snapshot(build_snapshot(
            cycle="paper_trading", signal="NO TRADE", action="SKIPPED_SESSION",
            indicators={}, session={"label": session_label, "active": False},
            news={"blocked": False, "event": None, "minutes_away": None},
            risk={"allowed": None, "reason": None}, timestamp=timestamp,
        ))
        return

    # 2. News filter
    print("Checking economic calendar...")
    news_blocked, news_event, minutes_away = check_news_filter()
    if news_blocked:
        send_message(
            f"🚫 High impact USD news detected — Trading paused\n\n"
            f"📰 Event:    {news_event}\n"
            f"⏱ Distance: ~{minutes_away} min\n"
            f"⏰ Time:     {timestamp}"
        )
        log_snapshot(build_snapshot(
            cycle="paper_trading", signal="NO TRADE", action="SKIPPED_NEWS",
            indicators={}, session={"label": session_label, "active": True},
            news={"blocked": True, "event": news_event, "minutes_away": minutes_away},
            risk={"allowed": None, "reason": None}, timestamp=timestamp,
        ))
        return

    # 3. Fetch market data
    print("Downloading market data...")
    data_1h, data_15m, data_5m = fetch_live_data()
    if data_1h.empty or data_15m.empty or data_5m.empty:
        print("Failed to fetch market data.")
        log_snapshot(build_snapshot(
            cycle="paper_trading", signal="NO TRADE", action="SKIPPED_NO_DATA",
            indicators={}, session={"label": session_label, "active": True},
            news={"blocked": False, "event": None, "minutes_away": None},
            risk={"allowed": None, "reason": None}, timestamp=timestamp,
        ))
        return

    # 4. Calculate indicators (EMA periods come from config: EMA_FAST / EMA_SLOW)
    ema50_1h   = current_ema(data_1h["Close"],  EMA_FAST)
    ema200_1h  = current_ema(data_1h["Close"],  EMA_SLOW)
    atr        = current_atr(data_1h)
    ema50_15m  = current_ema(data_15m["Close"], EMA_FAST)
    ema200_15m = current_ema(data_15m["Close"], EMA_SLOW)
    rsi_5m     = current_rsi(data_5m["Close"])
    price      = round(data_5m["Close"].iloc[-1], 2)

    print(f"Price: {price}  RSI(5M): {rsi_5m}  ATR: {atr}")
    bullish_1h  = ema50_1h  > ema200_1h
    bullish_15m = ema50_15m > ema200_15m

    # Build shared indicator + session/news dicts used by debug logging below
    _indicators_snap = {
        "price":             price,
        "rsi_5m":            rsi_5m,
        "ema50_1h":          ema50_1h,
        "ema200_1h":         ema200_1h,
        "ema50_15m":         ema50_15m,
        "ema200_15m":        ema200_15m,
        "atr":               atr,
        "trend_1h_bullish":  bullish_1h,
        "trend_15m_bullish": bullish_15m,
        "rsi_oversold":      rsi_5m < RSI_OVERSOLD,
        "rsi_overbought":    rsi_5m > RSI_OVERBOUGHT,
    }
    _session_snap = {"label": session_label, "active": True}
    _news_snap    = {"blocked": False, "event": None, "minutes_away": None}

    # 5. Load all states (paper trades + risk engine + strategy manager + cooldown)
    state           = load_state()
    balance         = get_account_info().get("balance", PAPER_STARTING_BALANCE)
    risk_state      = load_risk_state(balance)
    strategy_state  = strategy_manager.load_state()
    cooldown_state  = cooldown_manager.load_state()
    print(f"Account balance: ${balance}  Open trades: {len(state['open_trades'])}")

    # 6. Update open trades — may close some, may update risk engine, strategy stats,
    #    and the cooldown manager's consecutive-loss counter.
    check_open_trades(
        state, risk_state, price, timestamp,
        strategy_state=strategy_state,
        cooldown_state=cooldown_state,
    )

    # 7. Check risk-engine protection BEFORE looking for new signals
    allowed, reason = check_protection(risk_state)
    if not allowed:
        msg = (
            f"🛡 PROTECTION ACTIVE — No new trades\n\n"
            f"⚠️  Reason: {reason}\n"
            f"⏰ Time:   {timestamp}\n\n"
            f"{risk_block(risk_state)}"
        )
        print(msg)
        send_message(msg)
        log_snapshot(build_snapshot(
            cycle="paper_trading", signal="NO TRADE", action="SKIPPED_RISK",
            indicators=_indicators_snap, session=_session_snap, news=_news_snap,
            risk={"allowed": False, "reason": reason}, timestamp=timestamp,
        ))
        save_state(state)
        save_risk_state(risk_state)
        # IMPORTANT: persist strategy stats too — check_open_trades() above may
        # have closed trades and updated per-strategy W/L. Skipping this save
        # would silently drop those outcomes on protection-blocked cycles.
        strategy_manager.save_state(strategy_state)
        cooldown_manager.save_state(cooldown_state)
        return

    # Detect regime now — needed for both strategy selection and the score
    regime_info = detect_regime(data_1h)

    # Check extreme-volatility cooldown now that we have regime data.
    # Uses the regime's atr_ratio (1.0 = baseline ATR) for an adaptive duration.
    atr_ratio_val = regime_info.get("atr_ratio", 1.0)
    cooldown_manager.check_volatility_cooldown(cooldown_state, atr_ratio=atr_ratio_val)

    # 7b. Cooldown protection — skip new trades while the bot is paused.
    #     (Separate from the risk-engine check so cooldown state is always saved.)
    if cooldown_manager.is_in_cooldown(cooldown_state):
        status = cooldown_manager.get_status(cooldown_state)
        msg = (
            f"⏳ COOLDOWN ACTIVE — No new trades\n\n"
            f"📋 Reason:   {status['reason']}\n"
            f"⏳ Remaining: {status['minutes_remaining']:.0f} min\n"
            f"⏰ Resumes:  {status['expires_at']}\n\n"
            f"⏰ Time:     {timestamp}\n\n"
            f"{risk_block(risk_state)}"
        )
        print(msg)
        send_message(msg)
        log_snapshot(build_snapshot(
            cycle="paper_trading", signal="NO TRADE", action="SKIPPED_COOLDOWN",
            indicators=_indicators_snap, session=_session_snap, news=_news_snap,
            risk={"allowed": True, "reason": "cooldown_active"}, regime=regime_info,
            timestamp=timestamp,
        ))
        save_state(state)
        save_risk_state(risk_state)
        strategy_manager.save_state(strategy_state)
        cooldown_manager.save_state(cooldown_state)
        return

    # 8. Pick a strategy for this market regime, then ask it for a signal.
    #    The selection itself updates strategy_state's active_strategy field.
    selection = strategy_manager.select_strategy(
        strategy_state,
        regime=regime_info.get("regime",     "Unknown"),
        volatility=regime_info.get("volatility", "Unknown"),
    )
    print(f"Active strategy: {selection['display_name'] or '⚠️ none'}  — {selection['reason']}")

    if selection["strategy"] is None:
        signal = "NO TRADE"
    else:
        ctx = StrategyContext(
            price=price, rsi_5m=rsi_5m,
            bullish_1h=bullish_1h, bullish_15m=bullish_15m,
            atr=atr,
            regime=regime_info.get("regime",     "Unknown"),
            volatility=regime_info.get("volatility", "Unknown"),
            data_1h=data_1h,
        )
        signal = selection["strategy"].evaluate(ctx)

    already_open = any(t["signal"] == signal for t in state["open_trades"])

    # Compute trade quality score (0-100) for this setup
    _score_result = score_trade_setup(
        signal=signal,
        bullish_1h=bullish_1h, bullish_15m=bullish_15m,
        rsi_5m=rsi_5m,
        regime=regime_info.get("regime", "Unknown"),
        volatility=regime_info.get("volatility", "Unknown"),
        trend_strength=regime_info.get("trend_strength", 0.0),
        consistency=regime_info.get("consistency", 0.0),
        atr_ratio=regime_info.get("atr_ratio", 1.0),
        session_label=session_label, session_active=True,
        news_blocked=False, minutes_to_news=minutes_away,
        risk_allowed=True,
    )
    print(f"Setup quality: {_score_result['score']}/100 ({_score_result['grade']})")

    # 8a. Execution control — evaluate whether this setup should be traded
    _exec_decision = evaluate_execution(
        signal=signal,
        score=_score_result["score"],
        grade=_score_result["grade"],
        volatility=regime_info.get("volatility", "Normal"),
        regime=regime_info.get("regime",     "Unknown"),
        consecutive_losses=risk_state.get("consecutive_losses", 0),
    )
    print(f"Execution: {_exec_decision['priority']} Priority  "
          f"{'✅ Approved' if _exec_decision['approved'] else '🚫 Blocked'}"
          + (f"  — {_exec_decision['reason']}" if not _exec_decision["approved"] else ""))

    if signal != "NO TRADE" and not already_open and _exec_decision["approved"]:
        stop_loss, take_profit = compute_sl_tp(signal, price, atr)
        lot_info = calculate_lot_size(balance, price, stop_loss)
        _debug_snap = build_snapshot(
            cycle="paper_trading", signal=signal, action="TRADE_OPENED",
            indicators=_indicators_snap, session=_session_snap, news=_news_snap,
            risk={"allowed": True, "reason": None}, regime=regime_info,
            stop_loss=stop_loss, take_profit=take_profit, timestamp=timestamp,
            score=_score_result,
        )
        log_snapshot(_debug_snap)
        record_decision(_exec_decision)
        strategy_manager.record_trade_opened(strategy_state, selection["name"])
        open_new_trade(
            state, risk_state, lot_info,
            signal, price, stop_loss, take_profit, session_label, timestamp,
            regime_info=regime_info,
            score_result=_score_result,
            exec_decision=_exec_decision,
            selection=selection,
        )
        # Track the trade in the cooldown frequency window and activate a
        # cooldown if the per-window limit has just been reached.
        cooldown_manager.record_trade_opened(cooldown_state, timestamp)
        cooldown_manager.check_frequency_cooldown(cooldown_state)

    elif signal != "NO TRADE" and not already_open and not _exec_decision["approved"]:
        # Execution controller blocked this setup — log and alert
        _debug_snap = build_snapshot(
            cycle="paper_trading", signal=signal, action="SKIPPED_EXECUTION",
            indicators=_indicators_snap, session=_session_snap, news=_news_snap,
            risk={"allowed": True, "reason": None}, regime=regime_info,
            timestamp=timestamp, score=_score_result,
        )
        log_snapshot(_debug_snap)
        record_decision(_exec_decision)

        total_closed = state["wins"] + state["losses"]
        win_rate     = round(state["wins"] / total_closed * 100, 1) if total_closed else 0
        pnl_icon     = "🟢" if state["total_pnl_usd"] >= 0 else "🔴"
        direction_icon = "🟢" if signal == "BUY" else "🔴"

        send_message(
            f"🚫 TRADE BLOCKED — Execution Control\n\n"
            f"{direction_icon} Signal:    {signal} XAUUSD\n"
            f"{exec_telegram_line(_exec_decision)}\n\n"
            f"🕐 Session:  {session_label}\n"
            f"⏰ Time:     {timestamp}\n"
            f"💰 Price:    {price}\n\n"
            f"{risk_block(risk_state)}\n\n"
            f"── Running Statistics ──\n"
            f"📂 Open Trades:   {len(state['open_trades'])}\n"
            f"📈 Closed Trades: {total_closed}\n"
            f"✅ Wins:          {state['wins']}\n"
            f"❌ Losses:        {state['losses']}\n"
            f"🎯 Win Rate:      {win_rate}%\n"
            f"{pnl_icon} Total P&L:    ${state['total_pnl_usd']}"
        )

    else:
        _pt_action = "SKIPPED_DUPLICATE" if signal != "NO TRADE" else "SKIPPED_NO_SIGNAL"
        _debug_snap = build_snapshot(
            cycle="paper_trading", signal=signal, action=_pt_action,
            indicators=_indicators_snap, session=_session_snap, news=_news_snap,
            risk={"allowed": True, "reason": None}, regime=regime_info,
            timestamp=timestamp, score=_score_result,
        )
        log_snapshot(_debug_snap)
        print("No valid trade setup at this time.")
        total_closed = state["wins"] + state["losses"]
        win_rate     = round(state["wins"] / total_closed * 100, 1) if total_closed else 0
        pnl_icon     = "🟢" if state["total_pnl_usd"] >= 0 else "🔴"

        # Append the optional conditions checklist to the "no trade" alert
        _debug_block = build_telegram_debug_block(_debug_snap)
        _debug_section = f"\n\n{_debug_block}" if _debug_block else ""

        send_message(
            f"⏸ No valid trade setup\n\n"
            f"🕐 Session: {session_label}\n"
            f"⏰ Time:    {timestamp}\n"
            f"💰 Price:   {price}\n"
            f"📊 RSI(5M): {rsi_5m}\n\n"
            f"{risk_block(risk_state)}\n\n"
            f"── Running Statistics ──\n"
            f"📂 Open Trades:   {len(state['open_trades'])}\n"
            f"📈 Closed Trades: {total_closed}\n"
            f"✅ Wins:          {state['wins']}\n"
            f"❌ Losses:        {state['losses']}\n"
            f"🎯 Win Rate:      {win_rate}%\n"
            f"{pnl_icon} Total P&L:    ${state['total_pnl_usd']}"
            f"{_debug_section}"
        )

    # 9. Persist everything
    save_state(state)
    save_risk_state(risk_state)
    strategy_manager.save_state(strategy_state)
    cooldown_manager.save_state(cooldown_state)
    print(f"State saved to {PAPER_TRADES_FILE}")


if __name__ == "__main__":
    main()
