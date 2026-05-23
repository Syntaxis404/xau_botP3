"""
watchdog.py
───────────
Persistent monitoring loop for the XAUUSD bot.

This is the main entry point for long-running deployment.
It wraps paper_trading.main() in a recovery loop that handles:

  - Automatic restart on crash
  - Safe shutdown on SIGTERM / SIGINT
  - MT5 reconnection handling
  - Startup and post-crash state recovery
  - Runtime stability monitoring
  - Telegram alerts for key lifecycle events

Dashboard control commands (written via the API to trades/bot_control.json):
  running        — normal operation (default)
  paused         — skip trading cycles, keep loop alive
  emergency_stop — exit immediately

Run this for long-running deployments:

    python watchdog.py

The loop fires every CYCLE_SECONDS (default: 5 minutes).
After a crash it retries after RETRY_DELAY seconds.

Environment variables (optional):
    CYCLE_SECONDS  — seconds between cycles (default: 300)
    RETRY_DELAY    — seconds to wait before retrying after a crash (default: 30)
"""

# ── Environment bootstrap (must be first — stdlib only) ────────────────────────
# Detects and auto-installs missing Python packages before any other imports.
# env_repair.py uses only stdlib so it is always importable even when the
# environment is broken.
import sys as _sys_boot, os as _os_boot
_sys_boot.path.insert(0, _os_boot.path.dirname(_os_boot.path.abspath(__file__)))
try:
    from env_repair import repair_environment as _repair_env
    _repair_env()
    del _repair_env
except Exception as _bootstrap_err:
    print(f"[ENV] Bootstrap warning: {_bootstrap_err}")
finally:
    del _sys_boot, _os_boot
# ──────────────────────────────────────────────────────────────────────────────

import os
import signal
import time
import traceback
from datetime import datetime, timezone

from runtime_state import (
    load_runtime_state,
    save_runtime_state,
    record_startup,
    record_crash,
    record_recovery,
    record_health_check,
    record_shutdown,
    record_paused,
    record_resumed,
    record_last_cycle,
    format_uptime,
    get_health_summary,
)
from crash_logger import log_crash, get_recent_crashes
from telegram_bot import send_message
from bot_control import load_control, get_command
from diagnostics import run_startup_diagnostics
import paper_trading
import mt5_connector

# ── Configuration ─────────────────────────────────────────────────────────────

CYCLE_SECONDS      = int(os.getenv("CYCLE_SECONDS", "300"))   # 5 minutes
RETRY_DELAY        = int(os.getenv("RETRY_DELAY",   "30"))    # 30 seconds
PAUSE_POLL_SECONDS = 30   # how often to re-check control state while paused
MAX_RETRIES_WARN   = 5    # consecutive failures before escalation warning
CRITICAL_THRESHOLD = 10   # consecutive failures before critical alert

# ── Shutdown flag (set by SIGTERM / SIGINT or emergency_stop command) ─────────

_shutdown = False


def _handle_signal(signum, frame):
    global _shutdown
    _shutdown = True
    print(f"[WATCHDOG] Signal {signum} received — initiating clean shutdown...")


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT,  _handle_signal)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _sleep_interruptible(seconds: float) -> None:
    """Sleep in 1-second increments so SIGTERM is handled quickly."""
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(1.0, seconds - elapsed))
        elapsed += 1.0


def _sleep_with_control_check(seconds: float) -> None:
    """
    Sleep but check the control file every 5 seconds.

    Breaks early if:
      - SIGTERM / SIGINT received (_shutdown flag)
      - Control command changes away from "running"

    This ensures Pause / Stop / Emergency Stop are acted on within 5 seconds
    even when the bot is in the middle of a long inter-cycle wait.
    """
    global _shutdown
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(5.0, seconds - elapsed))
        elapsed += 5.0
        if not _shutdown:
            try:
                cmd = get_command()
            except Exception:
                cmd = "running"
            if cmd != "running":
                break   # wake up; main loop will handle the transition


# ── Control command transitions ───────────────────────────────────────────────

def _on_command_change(old_cmd: str, new_cmd: str, runtime: dict) -> None:
    """
    React to a control command transition.

    Sends one Telegram alert and updates runtime state.
    Only called when the command actually changes value.
    """
    if new_cmd == "paused":
        record_paused(runtime)
        print(f"[WATCHDOG] Bot PAUSED at {_now()} (dashboard control)")
        try:
            send_message(
                f"⏸ XAUUSD BOT PAUSED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"Trading cycles are suspended.\n"
                f"Use the dashboard to resume."
            )
        except Exception as e:
            print(f"[WATCHDOG] Pause alert failed: {e}")

    elif new_cmd == "running" and old_cmd == "paused":
        record_resumed(runtime)
        print(f"[WATCHDOG] Bot RESUMED at {_now()} (dashboard control)")
        try:
            send_message(
                f"▶️ XAUUSD BOT RESUMED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"Trading cycles have resumed normally."
            )
        except Exception as e:
            print(f"[WATCHDOG] Resume alert failed: {e}")

    elif new_cmd == "stop":
        print(f"[WATCHDOG] STOP requested at {_now()} (dashboard control)")
        record_shutdown(runtime)
        save_runtime_state(runtime)
        try:
            send_message(
                f"🛑 XAUUSD BOT STOPPED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"The bot shut down cleanly.\n"
                f"Restart it from the dashboard when ready."
            )
        except Exception as e:
            print(f"[WATCHDOG] Stop alert failed: {e}")

    elif new_cmd == "emergency_stop":
        print(f"[WATCHDOG] EMERGENCY STOP at {_now()} (dashboard control)")
        record_shutdown(runtime)
        save_runtime_state(runtime)
        try:
            send_message(
                f"🆘 EMERGENCY STOP ACTIVATED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"⚠️ All trading has been halted immediately.\n"
                f"Restart the bot from the dashboard when ready."
            )
        except Exception as e:
            print(f"[WATCHDOG] Emergency stop alert failed: {e}")


# ── MT5 reconnection ──────────────────────────────────────────────────────────

def _try_mt5_reconnect(runtime: dict) -> None:
    """
    Attempt to reconnect to the MT5 terminal if we are in live demo mode.
    On Linux (simulation mode) this is a harmless no-op.
    """
    try:
        conn = mt5_connector.connect()
        mode = conn.get("mode", "simulation")

        if mode == "simulation":
            return  # paper / simulation mode — nothing to reconnect

        if conn["success"]:
            record_health_check(runtime, ok=True, note="MT5 reconnected OK")
            send_message(
                f"🔌 MT5 RECONNECTED\n\n"
                f"⏰ Time:    {_now()}\n"
                f"🖥 Server:  {conn['account'].get('server', '?')}\n"
                f"💳 Account: #{conn['account'].get('login', '?')}\n"
                f"✅ Connection restored."
            )
        else:
            record_health_check(runtime, ok=False, note="MT5 reconnect failed")
            send_message(
                f"⚠️ MT5 RECONNECTION FAILED\n\n"
                f"⏰ Time:    {_now()}\n"
                f"❌ Reason:  {conn.get('message', 'unknown')}\n"
                f"The bot will keep retrying on the next cycle."
            )
    except Exception as e:
        print(f"[WATCHDOG] MT5 reconnect error: {e}")
        record_health_check(runtime, ok=False, note=f"MT5 reconnect exception: {e}")


# ── Cycle runner ──────────────────────────────────────────────────────────────

def _run_cycle(runtime: dict) -> bool:
    """
    Execute one paper-trading cycle.

    Returns True on success, False on any exception.
    Telegram alerts are sent based on the consecutive failure count.
    """
    try:
        paper_trading.main()

        # ── Success ──────────────────────────────────────────────────────────
        was_failing = runtime.get("consecutive_failures", 0) > 0
        record_health_check(runtime, ok=True, note="cycle OK")
        record_last_cycle(runtime)

        if was_failing:
            record_recovery(runtime, "Cycle completed successfully after failures")
            send_message(
                f"✅ BOT RECOVERED\n\n"
                f"⏰ Time:    {_now()}\n"
                f"⏱ Uptime:  {format_uptime(runtime)}\n"
                f"🔄 Run #:   {runtime['restart_count']}\n"
                f"📊 Total crashes all-time: {runtime['total_crashes']}\n\n"
                f"The bot has resumed normal operation."
            )
        return True

    except Exception as e:
        # ── Failure ──────────────────────────────────────────────────────────
        err_str = str(e) or type(e).__name__
        tb_str  = traceback.format_exc()
        print(f"[WATCHDOG] Cycle error: {err_str}\n{tb_str}")

        log_crash(e, context="paper_trading_cycle")
        record_crash(runtime, err_str)
        record_health_check(runtime, ok=False, note=err_str[:120])
        save_runtime_state(runtime)

        failures = runtime.get("consecutive_failures", 0)

        if failures == 1:
            send_message(
                f"⚠️ BOT CYCLE FAILED — Retrying\n\n"
                f"⏰ Time:    {_now()}\n"
                f"❌ Error:   {err_str[:250]}\n"
                f"🔁 Retry in {RETRY_DELAY}s\n\n"
                f"⏱ Uptime:  {format_uptime(runtime)}"
            )

        elif failures == MAX_RETRIES_WARN:
            recent = get_recent_crashes(3)
            errors = "\n".join(f"  • {c['error']}: {c['message'][:80]}" for c in recent)
            send_message(
                f"🚨 BOT REPEATED FAILURES ({failures} in a row)\n\n"
                f"⏰ Time:    {_now()}\n"
                f"📊 Recent errors:\n{errors}\n\n"
                f"📈 Total crashes: {runtime['total_crashes']}\n"
                f"⏱ Uptime:  {format_uptime(runtime)}\n\n"
                f"The bot is still running and retrying automatically."
            )

        elif failures >= CRITICAL_THRESHOLD and failures % 5 == 0:
            send_message(
                f"🆘 CRITICAL — BOT UNSTABLE ({failures} consecutive failures)\n\n"
                f"⏰ Time:    {_now()}\n"
                f"❌ Last error: {err_str[:200]}\n"
                f"📊 Total crashes: {runtime['total_crashes']}\n"
                f"⏱ Uptime:  {format_uptime(runtime)}\n\n"
                f"Manual intervention may be required.\n"
                f"Check logs/crash_log.jsonl for full tracebacks."
            )

        return False


# ── Startup alert ─────────────────────────────────────────────────────────────

def _get_quick_price() -> str:
    """
    Try to fetch the current XAUUSD price with a short timeout.
    Returns a formatted string or '—' if unavailable.
    """
    try:
        import yfinance as yf
        ticker = yf.Ticker("GC=F")
        hist = ticker.history(period="1d", interval="5m")
        if not hist.empty:
            price = hist["Close"].iloc[-1]
            return f"${price:,.2f}"
    except Exception:
        pass
    return "—"


def _get_active_strategies() -> str:
    """Read strategy_stats.json and return a short summary of enabled strategies."""
    try:
        import json
        stats_file = os.path.join("trades", "strategy_stats.json")
        with open(stats_file) as f:
            data = json.load(f)
        strategies = data.get("strategies", {})
        active = [
            k.replace("_", " ").title()
            for k, v in strategies.items()
            if isinstance(v, dict) and v.get("effectively_enabled", True)
        ]
        return ", ".join(active) if active else "All enabled"
    except Exception:
        return "Trend Following, Mean Reversion, Breakout Momentum"


def _send_startup_alert(runtime: dict, diag: dict | None = None) -> None:
    """Send a Telegram alert on startup with price, strategies, and health info."""
    prev_runs    = runtime["restart_count"]
    prev_crashes = runtime["total_crashes"]

    if prev_runs > 1:
        history = (
            f"🔄 Run #{prev_runs}  •  💥 Lifetime crashes: {prev_crashes}\n"
        )
        if runtime.get("last_crash_at"):
            history += f"⏱ Last crash: {runtime['last_crash_at']}\n"
    else:
        history = "🆕 First run — no prior crash history.\n"

    # Fetch price (best-effort, non-blocking)
    price = _get_quick_price()
    strategies = _get_active_strategies()

    # Config health note
    config_note = ""
    if diag and not diag["telegram"]["ok"]:
        config_note = "⚠️ Note: Telegram credentials may be incomplete.\n"

    send_message(
        f"🤖 XAUUSD BOT ONLINE\n"
        f"{'─' * 28}\n"
        f"⏰ Started:    {_now()}\n"
        f"💰 Mode:       Paper Trading\n"
        f"📊 XAUUSD:     {price}\n"
        f"🧠 Strategies: {strategies}\n"
        f"🔁 Cycle:      Every {CYCLE_SECONDS // 60} min\n"
        f"{'─' * 28}\n"
        f"{history}"
        f"{'─' * 28}\n"
        f"✅ Monitoring active — dashboard is live.\n"
        f"{config_note}"
    )


# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    global _shutdown
    print(f"[WATCHDOG] XAUUSD bot watchdog starting at {_now()}")

    # Run startup diagnostics (validates Telegram, MT5, filesystem)
    diag = None
    try:
        diag = run_startup_diagnostics()
    except Exception as e:
        print(f"[WATCHDOG] Diagnostics error: {e}")

    # Write config health file so the dashboard can show credential sources
    try:
        from config_health import write_health
        write_health()
        print("[WATCHDOG] Config health written to trades/config_health.json")
    except Exception as e:
        print(f"[WATCHDOG] Config health write failed: {e}")

    # Load (or create) persistent runtime state
    runtime = load_runtime_state()
    record_startup(runtime)
    save_runtime_state(runtime)

    # Send startup Telegram alert
    try:
        _send_startup_alert(runtime, diag=diag)
    except Exception as e:
        print(f"[WATCHDOG] Startup alert failed: {e}")

    print(f"[WATCHDOG] Loop started — cycle every {CYCLE_SECONDS}s, retry after {RETRY_DELAY}s")

    _last_cmd = "running"   # track previous command to detect transitions

    while not _shutdown:
        # ── 1. Read the current dashboard control command ─────────────────────
        try:
            ctrl = load_control()
            cmd  = ctrl.get("command", "running")
        except Exception:
            cmd = "running"   # safe default if control file is unreadable

        # ── 2. React to command transitions (one Telegram alert per change) ────
        if cmd != _last_cmd:
            _on_command_change(_last_cmd, cmd, runtime)
            _last_cmd = cmd
            save_runtime_state(runtime)

        # ── 3. Stop or Emergency stop — exit the loop immediately ─────────────
        if cmd in ("stop", "emergency_stop") or _shutdown:
            _shutdown = True
            break

        # ── 4. Paused — hold position, poll every 5 s ─────────────────────────
        if cmd == "paused":
            print(f"[WATCHDOG] Paused — holding at {_now()}")
            _sleep_with_control_check(PAUSE_POLL_SECONDS)
            continue

        # ── 5. Running — execute one trading cycle ────────────────────────────
        cycle_start = time.time()

        print(
            f"[WATCHDOG] Running cycle at {_now()} "
            f"(uptime: {format_uptime(runtime)}, "
            f"failures: {runtime.get('consecutive_failures', 0)})"
        )

        success = _run_cycle(runtime)
        save_runtime_state(runtime)

        if not success:
            _try_mt5_reconnect(runtime)
            wait = RETRY_DELAY
        else:
            elapsed = time.time() - cycle_start
            wait    = max(0.0, CYCLE_SECONDS - elapsed)

        if not _shutdown:
            print(f"[WATCHDOG] Waiting {wait:.0f}s until next cycle...")
            _sleep_with_control_check(wait)   # wakes within 5 s on any control change

    # ── Clean shutdown ────────────────────────────────────────────────────────
    print(f"[WATCHDOG] Shutting down cleanly at {_now()}")

    # Only record shutdown here if emergency_stop hasn't already done it
    if runtime.get("status") != "stopped":
        record_shutdown(runtime)
        save_runtime_state(runtime)

    try:
        send_message(
            f"🛑 XAUUSD BOT STOPPED\n\n"
            f"⏰ Time:      {_now()}\n"
            f"⏱ Uptime:    {format_uptime(runtime)}\n"
            f"🔄 Run #:     {runtime['restart_count']}\n"
            f"💥 Lifetime crashes: {runtime['total_crashes']}\n\n"
            f"The bot was shut down cleanly."
        )
    except Exception as e:
        print(f"[WATCHDOG] Shutdown alert failed: {e}")

    print("[WATCHDOG] Shutdown complete.")


if __name__ == "__main__":
    main()
