"""
market_data.py
──────────────
Handles all market data fetching from Yahoo Finance.

Timeframes and lookback windows come from config.py (TF_1H, TF_15M, TF_5M)
so you can tune them without editing this file.

Functions:
  fetch_ohlcv()      → download OHLCV data for any interval/period
  fetch_live_data()  → fetch the three timeframes used by the live bot
"""

import pandas as pd
import yfinance as yf
from config import SYMBOL, TF_1H, TF_15M, TF_5M


def fetch_ohlcv(interval: str, period: str) -> pd.DataFrame:
    """
    Download XAUUSD OHLCV data.

    Args:
        interval: Candle size, e.g. "5m", "15m", "1h"
        period:   Lookback window, e.g. "2d", "8d", "60d", "6mo"

    Returns:
        pandas DataFrame with columns: Open, High, Low, Close, Volume
    """
    return yf.Ticker(SYMBOL).history(period=period, interval=interval)


def fetch_live_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Fetch the three timeframes needed for live signal generation.
    Settings come from TF_1H, TF_15M, TF_5M in config.py.

    Returns:
        (data_1h, data_15m, data_5m) — each a pandas DataFrame
    """
    data_1h  = fetch_ohlcv(TF_1H["interval"],  TF_1H["period"])
    data_15m = fetch_ohlcv(TF_15M["interval"], TF_15M["period"])
    data_5m  = fetch_ohlcv(TF_5M["interval"],  TF_5M["period"])
    return data_1h, data_15m, data_5m
