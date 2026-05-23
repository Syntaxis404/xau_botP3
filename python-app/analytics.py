"""
analytics.py
────────────
Performance analytics engine for the XAUUSD bot.

Reads `trades/paper_trades.json` and returns a comprehensive performance
report covering every metric a serious trader cares about:

  • Win rate, total trades, wins/losses
  • Gross profit, gross loss, net P&L
  • Average winning trade, average losing trade
  • Profit factor      (gross profit / gross loss)
  • Expectancy         (expected $ per trade)
  • Maximum drawdown   ($ and % from peak equity)
  • Consecutive wins & losses (current streak + historical max)
  • Best trading session   (by net P&L)
  • Best trading hour      (by net P&L) — UTC hours, our "timeframe"
  • BUY vs SELL breakdown
  • Recent trades          (last 10, ready for the dashboard)

Each closed trade is expected to contain at minimum:
    pnl_usd OR pnl   (number, positive = win, negative = loss)
    result           ("WIN" or "LOSS")
    signal           ("BUY" or "SELL")
    session          (e.g. "London", "New York", "London + New York")
    opened_at        ("YYYY-MM-DD HH:MM UTC")

The script can also be run directly:
    python analytics.py            # pretty-prints the report
    python analytics.py --json     # outputs raw JSON (used by the API server)
"""

import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from statistics import mean

from config import PAPER_TRADES_FILE


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _trade_pnl(trade: dict) -> float:
    """
    Return a trade's USD P&L, supporting both old and new field names.

    Safely returns 0.0 if the field is missing, None, or not a valid number —
    a single malformed trade should never crash the whole analytics report.
    """
    raw = trade.get("pnl_usd")
    if raw is None:
        raw = trade.get("pnl")
    if raw is None:
        return 0.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _safe_mean(values: list) -> float:
    """Mean that returns 0.0 instead of crashing on an empty list."""
    return round(mean(values), 2) if values else 0.0


def _parse_hour(timestamp: str) -> int | None:
    """Extract the UTC hour from an `opened_at` string like '2026-05-22 14:35 UTC'."""
    try:
        return datetime.strptime(timestamp[:16], "%Y-%m-%d %H:%M").hour
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Data loading
# ──────────────────────────────────────────────────────────────────────────────

def load_closed_trades() -> list:
    """
    Read the closed trades from paper_trades.json.

    Returns an empty list if the file is missing, unreadable, malformed,
    or has the wrong shape — the analytics report should always be safe
    to render, even on a fresh install.
    """
    if not os.path.isfile(PAPER_TRADES_FILE):
        return []
    try:
        with open(PAPER_TRADES_FILE) as f:
            state = json.load(f)
        closed = state.get("closed_trades", [])
        return closed if isinstance(closed, list) else []
    except (OSError, ValueError):
        return []


# ──────────────────────────────────────────────────────────────────────────────
# Core metric calculations
# ──────────────────────────────────────────────────────────────────────────────

def _drawdown(trades: list) -> dict:
    """
    Walk the equity curve and find the worst peak-to-trough drop.

    Returns:
        {
          "max_drawdown_usd": -120.50,    # most negative drop
          "max_drawdown_pct": 2.41,       # drop as % of peak equity
          "peak_equity":     500.00,
          "current_equity":  379.50,
        }
    """
    equity      = 0.0
    peak        = 0.0
    max_dd_usd  = 0.0
    max_dd_pct  = 0.0

    for t in trades:
        equity += _trade_pnl(t)
        if equity > peak:
            peak = equity
        drop = equity - peak                                # ≤ 0
        if drop < max_dd_usd:
            max_dd_usd = drop
            # Peak might be 0 at the start — use trade count as denominator fallback
            max_dd_pct = abs(drop) / peak * 100 if peak > 0 else 0.0

    return {
        "max_drawdown_usd": round(max_dd_usd, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "peak_equity":      round(peak, 2),
        "current_equity":   round(equity, 2),
    }


def _streaks(trades: list) -> dict:
    """
    Compute current and historical streaks.

    Returns:
        {
          "current_streak":         3,     # negative if currently losing
          "current_streak_type":    "WIN", # "WIN", "LOSS", or "NONE"
          "max_consecutive_wins":   4,
          "max_consecutive_losses": 2,
        }
    """
    max_wins   = max_losses = 0
    cur_wins   = cur_losses = 0
    last_type  = "NONE"

    for t in trades:
        if t.get("result") == "WIN":
            cur_wins  += 1
            cur_losses = 0
            last_type  = "WIN"
            max_wins   = max(max_wins, cur_wins)
        elif t.get("result") == "LOSS":
            cur_losses += 1
            cur_wins    = 0
            last_type   = "LOSS"
            max_losses  = max(max_losses, cur_losses)

    current_streak = cur_wins if last_type == "WIN" else -cur_losses
    return {
        "current_streak":         current_streak,
        "current_streak_type":    last_type,
        "max_consecutive_wins":   max_wins,
        "max_consecutive_losses": max_losses,
    }


def _group_by(trades: list, key_fn) -> list:
    """
    Group trades by `key_fn(trade)` and compute per-bucket stats.
    Returns a list sorted by net P&L, descending.
    """
    buckets = defaultdict(list)
    for t in trades:
        key = key_fn(t)
        if key is None or key == "":
            continue
        buckets[key].append(t)

    rows = []
    for key, group in buckets.items():
        wins   = sum(1 for t in group if t.get("result") == "WIN")
        losses = sum(1 for t in group if t.get("result") == "LOSS")
        total  = wins + losses
        pnl    = sum(_trade_pnl(t) for t in group)
        rows.append({
            "key":      key,
            "trades":   total,
            "wins":     wins,
            "losses":   losses,
            "win_rate": round(wins / total * 100, 1) if total else 0.0,
            "net_pnl":  round(pnl, 2),
        })

    rows.sort(key=lambda r: r["net_pnl"], reverse=True)
    return rows


# ──────────────────────────────────────────────────────────────────────────────
# Score statistics
# ──────────────────────────────────────────────────────────────────────────────

def _score_stats(trades: list) -> dict:
    """
    Compute trade quality score statistics across all closed trades.

    Only trades that have a "score" field are included (older trades written
    before the scoring system was added will be silently skipped).

    Returns:
        {
          "scored_trades":    12,
          "avg_score":        67.3,
          "avg_score_wins":   74.1,    # None if no scored wins yet
          "avg_score_losses": 58.2,    # None if no scored losses yet
          "by_grade": [
              {"grade": "High Quality",   "count": 5},
              {"grade": "Medium Quality", "count": 5},
              {"grade": "Low Quality",    "count": 2},
          ],
        }
    """
    scored = [t for t in trades if t.get("score") is not None]
    if not scored:
        return {
            "scored_trades":    0,
            "avg_score":        None,
            "avg_score_wins":   None,
            "avg_score_losses": None,
            "by_grade":         [],
        }

    all_scores  = [t["score"] for t in scored]
    win_scores  = [t["score"] for t in scored if t.get("result") == "WIN"]
    loss_scores = [t["score"] for t in scored if t.get("result") == "LOSS"]

    grade_counts: dict = defaultdict(int)
    for t in scored:
        grade_counts[t.get("score_grade", "Unknown")] += 1
    by_grade = [
        {"grade": g, "count": c}
        for g, c in sorted(grade_counts.items(), key=lambda x: -x[1])
    ]

    return {
        "scored_trades":    len(scored),
        "avg_score":        round(sum(all_scores)  / len(all_scores),  1),
        "avg_score_wins":   round(sum(win_scores)  / len(win_scores),  1) if win_scores  else None,
        "avg_score_losses": round(sum(loss_scores) / len(loss_scores), 1) if loss_scores else None,
        "by_grade":         by_grade,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Main report assembly
# ──────────────────────────────────────────────────────────────────────────────

def compute_analytics(trades: list | None = None) -> dict:
    """
    Build the complete analytics report.

    Args:
        trades: List of closed trade dicts. If None, loads from disk.

    Returns:
        Dict with every metric ready for display in Telegram or the web UI.
    """
    if trades is None:
        trades = load_closed_trades()

    total = len(trades)
    if total == 0:
        return {
            "total_trades": 0,
            "wins": 0, "losses": 0,
            "win_rate": 0.0,
            "gross_profit": 0.0, "gross_loss": 0.0, "net_pnl": 0.0,
            "avg_profit":  0.0, "avg_loss":   0.0,
            "profit_factor": 0.0, "expectancy": 0.0,
            "max_drawdown_usd": 0.0, "max_drawdown_pct": 0.0,
            "peak_equity": 0.0, "current_equity": 0.0,
            "current_streak": 0, "current_streak_type": "NONE",
            "max_consecutive_wins": 0, "max_consecutive_losses": 0,
            "best_session": None, "by_session": [],
            "best_regime": None, "by_regime": [],
            "best_hour":    None, "by_hour":    [],
            "by_signal":    [],
            "recent_trades": [],
            "score_stats": _score_stats([]),
        }

    wins_list   = [_trade_pnl(t) for t in trades if t.get("result") == "WIN"]
    losses_list = [abs(_trade_pnl(t)) for t in trades if t.get("result") == "LOSS"]
    wins        = len(wins_list)
    losses      = len(losses_list)
    counted     = wins + losses

    gross_profit = round(sum(wins_list),   2)
    gross_loss   = round(sum(losses_list), 2)
    net_pnl      = round(gross_profit - gross_loss, 2)
    win_rate     = round(wins / counted * 100, 1) if counted else 0.0

    avg_profit   = _safe_mean(wins_list)
    avg_loss     = _safe_mean(losses_list)

    # Profit factor: a value of ∞ when there are no losing trades — cap at 99.99
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)

    # Expectancy: expected dollar P&L per trade going forward.
    # Computed from exact counts (not the rounded win_rate) to avoid drift,
    # which is mathematically equivalent to net_pnl / counted.
    expectancy = round((gross_profit - gross_loss) / counted, 2) if counted else 0.0

    dd      = _drawdown(trades)
    streaks = _streaks(trades)

    by_session = _group_by(trades, lambda t: t.get("session"))
    by_hour    = _group_by(trades, lambda t: _parse_hour(t.get("opened_at", "")))
    by_signal  = _group_by(trades, lambda t: t.get("signal"))
    # Market regime breakdown — uses the regime stored on each paper trade
    # at the moment it was opened. Older trades without regime data fall
    # into a separate "Unknown" bucket.
    by_regime  = _group_by(trades, lambda t: t.get("regime") or "Unknown")

    best_session = by_session[0]["key"] if by_session else None
    best_regime  = by_regime[0]["key"]  if by_regime  else None
    best_hour    = (
        f"{by_hour[0]['key']:02d}:00 UTC" if by_hour and by_hour[0]["key"] is not None else None
    )

    # Recent trades — last 10, newest first, with trimmed fields
    recent_trades = []
    for t in reversed(trades[-10:]):
        recent_trades.append({
            "id":          t.get("id"),
            "signal":      t.get("signal"),
            "result":      t.get("result"),
            "entry_price": t.get("entry_price"),
            "close_price": t.get("close_price"),
            "pnl_usd":     round(_trade_pnl(t), 2),
            "session":     t.get("session"),
            "opened_at":   t.get("opened_at"),
            "closed_at":   t.get("closed_at"),
        })

    return {
        "total_trades":           total,
        "wins":                   wins,
        "losses":                 losses,
        "win_rate":               win_rate,
        "gross_profit":           gross_profit,
        "gross_loss":             gross_loss,
        "net_pnl":                net_pnl,
        "avg_profit":             avg_profit,
        "avg_loss":               avg_loss,
        "profit_factor":          profit_factor,
        "expectancy":             expectancy,
        **dd,
        **streaks,
        "best_session":           best_session,
        "by_session":             by_session,
        "best_hour":              best_hour,
        "by_hour":                by_hour,
        "by_signal":              by_signal,
        "best_regime":            best_regime,
        "by_regime":              by_regime,
        "recent_trades":          recent_trades,
        "score_stats":            _score_stats(trades),
    }


# ──────────────────────────────────────────────────────────────────────────────
# CLI — used by the API server and for manual inspection
# ──────────────────────────────────────────────────────────────────────────────

def _pretty_print(report: dict) -> None:
    """Human-readable console output."""
    print("═" * 60)
    print("XAUUSD Bot — Performance Analytics")
    print("═" * 60)
    if report["total_trades"] == 0:
        print("No closed trades yet. Run paper_trading.py to start collecting data.")
        return

    print(f"Total trades:          {report['total_trades']}")
    print(f"Wins / Losses:         {report['wins']} / {report['losses']}")
    print(f"Win rate:              {report['win_rate']}%")
    print(f"Net P&L:               ${report['net_pnl']}")
    print(f"Gross profit / loss:   ${report['gross_profit']} / ${report['gross_loss']}")
    print(f"Average win / loss:    ${report['avg_profit']} / ${report['avg_loss']}")
    print(f"Profit factor:         {report['profit_factor']}")
    print(f"Expectancy / trade:    ${report['expectancy']}")
    print(f"Max drawdown:          ${report['max_drawdown_usd']} ({report['max_drawdown_pct']}%)")
    print(f"Max wins / losses run: {report['max_consecutive_wins']} / {report['max_consecutive_losses']}")
    print(f"Current streak:        {report['current_streak']} ({report['current_streak_type']})")
    print(f"Best session:          {report['best_session']}")
    print(f"Best hour (UTC):       {report['best_hour']}")
    if report["by_signal"]:
        print("\nBy signal:")
        for r in report["by_signal"]:
            print(f"  {r['key']:5}  trades={r['trades']:3}  win_rate={r['win_rate']:5}%  pnl=${r['net_pnl']}")


if __name__ == "__main__":
    report = compute_analytics()
    if "--json" in sys.argv:
        print(json.dumps(report))
    else:
        _pretty_print(report)
