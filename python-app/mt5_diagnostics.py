"""
mt5_diagnostics.py
──────────────────
Real MT5 connection diagnostics — attempts an actual MT5 initialization
and collects detailed account / symbol / broker info.

This script is designed to run safely on any platform:
  - Linux / Replit: MetaTrader5 package is unavailable; returns a clear
    explanation with the Linux limitation noted.
  - Windows with MT5 terminal: attempts a real connection and returns
    full account details.

Output is always valid JSON so the Node.js API can parse it.

Usage:
    python3 mt5_diagnostics.py            → prints JSON + writes trades/mt5_status.json
    python3 mt5_diagnostics.py --stdout   → prints JSON only (no file write)
"""

from __future__ import annotations

import json
import os
import sys
import time
import platform
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
STATUS_FILE = os.path.join(_HERE, "trades", "mt5_status.json")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ms_since(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


# ── Result builder helpers ─────────────────────────────────────────────────────

def _unavailable(reason: str, detail: str = "", limitation: str = "") -> dict:
    return {
        "available":       False,
        "initialized":     False,
        "connected":       False,
        "account_detected": False,
        "symbol_detected": False,
        "mode":            "unavailable",
        "reason":          reason,
        "detail":          detail,
        "limitation":      limitation,
        "account":         None,
        "symbol_info":     None,
        "response_ms":     None,
        "checked_at":      _now(),
        "platform":        platform.system(),
        "steps":           [],
    }


def _step(steps: list, name: str, ok: bool, msg: str) -> None:
    steps.append({"name": name, "ok": ok, "message": msg})
    tag = "✅" if ok else "❌"
    print(f"[MT5-DIAG] {tag} {name}: {msg}", file=sys.stderr)


# ── Main diagnostics routine ───────────────────────────────────────────────────

def run_diagnostics() -> dict:
    steps: list = []
    t_start = time.perf_counter()
    os_name = platform.system()

    # ── Step 1: Import the MetaTrader5 package ─────────────────────────────────
    try:
        import MetaTrader5 as mt5  # type: ignore[import]
        _step(steps, "Package Import", True, "MetaTrader5 package imported successfully")
    except ImportError as e:
        _step(steps, "Package Import", False,
              f"MetaTrader5 package not installed: {e}")
        limitation = ""
        if os_name != "Windows":
            limitation = (
                f"MetaTrader5 Python package only works on Windows (current OS: {os_name}). "
                "The MT5 terminal must be running locally for real connections. "
                "The bot runs in paper/simulation mode on Linux — this is expected and safe."
            )
        return _unavailable(
            reason="MetaTrader5 package not installed",
            detail=str(e),
            limitation=limitation,
        ) | {"steps": steps, "response_ms": _ms_since(t_start), "checked_at": _now()}

    # ── Step 2: Load credentials ───────────────────────────────────────────────
    sys.path.insert(0, _HERE)
    try:
        from config import MT5_LOGIN, MT5_PASSWORD, MT5_SERVER, MT5_SYMBOL  # type: ignore
    except Exception as e:
        _step(steps, "Load Credentials", False, f"Could not load config: {e}")
        return _unavailable("Config import failed", str(e)) | {
            "steps": steps, "response_ms": _ms_since(t_start), "checked_at": _now()
        }

    if not MT5_LOGIN or MT5_LOGIN == 0:
        _step(steps, "Credentials Check", False,
              "MT5_LOGIN is 0 — simulation mode; no real connection attempted")
        return {
            "available":        True,
            "initialized":      False,
            "connected":        False,
            "account_detected": False,
            "symbol_detected":  False,
            "mode":             "simulation",
            "reason":           "MT5_LOGIN not set — running in paper/simulation mode",
            "detail":           (
                "Set MT5_LOGIN, MT5_PASSWORD, and MT5_SERVER (via Replit Secrets "
                "or the setup wizard) to enable a real MT5 demo connection. "
                "Paper trading works fine without MT5."
            ),
            "limitation":       "",
            "account":          None,
            "symbol_info":      None,
            "response_ms":      _ms_since(t_start),
            "checked_at":       _now(),
            "platform":         os_name,
            "steps":            steps,
        }

    _step(steps, "Credentials Check", True,
          f"Login #{MT5_LOGIN} / Server: {MT5_SERVER or '(not set)'}")

    if not MT5_PASSWORD:
        _step(steps, "Password Check", False, "MT5_PASSWORD is not set")
    if not MT5_SERVER:
        _step(steps, "Server Check", False, "MT5_SERVER is not set")
    if not MT5_PASSWORD or not MT5_SERVER:
        return _unavailable(
            "Incomplete MT5 credentials",
            "MT5_PASSWORD and/or MT5_SERVER are missing.",
        ) | {"steps": steps, "response_ms": _ms_since(t_start), "checked_at": _now()}

    # ── Step 3: mt5.initialize() ───────────────────────────────────────────────
    t_init = time.perf_counter()
    try:
        ok = mt5.initialize(
            login=int(MT5_LOGIN),
            password=MT5_PASSWORD,
            server=MT5_SERVER,
            timeout=10_000,
        )
    except Exception as e:
        _step(steps, "MT5 Initialize", False, f"Exception: {e}")
        return _unavailable("MT5 initialization threw an exception", str(e)) | {
            "steps": steps, "response_ms": _ms_since(t_start), "checked_at": _now()
        }

    init_ms = _ms_since(t_init)

    if not ok:
        err = mt5.last_error()
        _step(steps, "MT5 Initialize", False, f"Failed — {err}")
        detail = str(err)
        # Common errors guidance
        if "terminal" in detail.lower() or "5001" in detail or "connection" in detail.lower():
            limitation = (
                "MT5 terminal is not running or not reachable. "
                "Make sure MetaTrader 5 is open and logged in on this Windows machine."
            )
        elif os_name != "Windows":
            limitation = (
                f"MT5 terminal requires Windows (current OS: {os_name}). "
                "Paper trading continues safely without MT5."
            )
        else:
            limitation = ""
        mt5.shutdown()
        return _unavailable("MT5 initialization failed", detail, limitation) | {
            "steps": steps, "response_ms": init_ms, "checked_at": _now()
        }

    _step(steps, "MT5 Initialize", True, f"Initialized in {init_ms} ms")

    # ── Step 4: Account info ───────────────────────────────────────────────────
    account = None
    account_ok = False
    try:
        acc = mt5.account_info()
        if acc:
            account_ok = True
            account = {
                "login":      acc.login,
                "name":       acc.name,
                "server":     acc.server,
                "currency":   acc.currency,
                "balance":    round(acc.balance,    2),
                "equity":     round(acc.equity,     2),
                "margin":     round(acc.margin,     2),
                "free_margin":round(acc.margin_free, 2),
                "leverage":   acc.leverage,
                "trade_mode": {0: "Demo", 1: "Contest", 2: "Real"}.get(acc.trade_mode, str(acc.trade_mode)),
                "demo":       acc.trade_mode in (0, 1),
            }
            _step(steps, "Account Info", True,
                  f"#{acc.login} | Balance: {acc.currency} {acc.balance:.2f} | Leverage: 1:{acc.leverage}")
        else:
            _step(steps, "Account Info", False, "account_info() returned None")
    except Exception as e:
        _step(steps, "Account Info", False, f"Exception: {e}")

    # ── Step 5: Symbol lookup — auto-detect across broker variants ────────────
    # Exness uses "XAUUSDm"; other brokers may use "XAUUSD", "XAUUSD.", etc.
    # We try the configured symbol first, then fall back through the candidate list.
    _SYMBOL_CANDIDATES = ["XAUUSDm", "XAUUSD", "XAUUSD.", "XAUUSD#", "GOLD"]
    configured = MT5_SYMBOL or "XAUUSDm"
    candidates = [configured] + [s for s in _SYMBOL_CANDIDATES if s != configured]

    symbol_info = None
    symbol_ok   = False
    active_sym  = configured

    for sym in candidates:
        try:
            mt5.symbol_select(sym, True)
            si = mt5.symbol_info(sym)
        except Exception as e:
            _step(steps, f"Symbol {sym}", False, f"Exception: {e}")
            continue

        if si is not None:
            symbol_ok  = True
            active_sym = sym
            was_hidden = not si.visible
            symbol_info = {
                "name":        si.name,
                "description": si.description,
                "bid":         si.bid,
                "ask":         si.ask,
                "spread":      si.spread,
                "digits":      si.digits,
                "trade_mode":  si.trade_mode,
                "visible":     si.visible,
            }
            note = " (was hidden — enabled automatically)" if was_hidden else ""
            _step(steps, f"Symbol {sym}", True,
                  f"Bid={si.bid} Ask={si.ask} Spread={si.spread}{note}")
            break
        else:
            _step(steps, f"Symbol {sym}", False, f"{sym} not found on this broker")

    if not symbol_ok:
        _step(steps, "Symbol Detection", False,
              f"No gold symbol found. Tried: {candidates}")

    mt5.shutdown()
    _step(steps, "MT5 Shutdown", True, "Connection closed cleanly")

    total_ms = _ms_since(t_start)

    result = {
        "available":        True,
        "initialized":      True,
        "connected":        account_ok,
        "account_detected": account_ok,
        "symbol_detected":  symbol_ok,
        "mode":             "demo_live" if account_ok else "connected_no_account",
        "reason":           "Connected successfully" if account_ok else "Initialized but account info unavailable",
        "detail":           "",
        "limitation":       "",
        "account":          account,
        "symbol_info":      symbol_info,
        "response_ms":      total_ms,
        "checked_at":       _now(),
        "platform":         os_name,
        "steps":            steps,
    }

    return result


# ── Entry point ────────────────────────────────────────────────────────────────

def write_status(result: dict) -> None:
    os.makedirs(os.path.join(_HERE, "trades"), exist_ok=True)
    with open(STATUS_FILE, "w") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    stdout_only = "--stdout" in sys.argv
    result = run_diagnostics()
    output = json.dumps(result, indent=2)
    print(output)
    if not stdout_only:
        write_status(result)
        print(f"\n[MT5-DIAG] Status written to {STATUS_FILE}", file=sys.stderr)
