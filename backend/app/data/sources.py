"""Real market & macro connectors: Yahoo Finance (via yfinance) and FRED CSV.

All connectors retry with exponential backoff and return tidy pandas frames
indexed by UTC timestamps. They are only ever called by the ingestion worker —
never from a user request — so upstream API usage stays fixed regardless of
traffic (blueprint section 7, "API Key & Cost Protection").
"""
from __future__ import annotations

import io
import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import TypeVar

import httpx
import pandas as pd

log = logging.getLogger("assay.sources")
T = TypeVar("T")

# Internal symbol -> Yahoo ticker. Gold/silver use front-month COMEX futures,
# the most widely available free proxy for spot XAU/XAG.
YAHOO_TICKERS: dict[str, str] = {
    "XAUUSD": "GC=F",
    "XAGUSD": "SI=F",
    "USDINR": "INR=X",
    "DXY": "DX-Y.NYB",
    "SPX": "^GSPC",
    "WTI": "CL=F",
}
YAHOO_MACRO = {"US10Y": "^TNX"}

# FRED series and the approximate publication lag used for point-in-time joins.
FRED_SERIES = {
    "CPI": ("CPIAUCSL", "monthly"),   # released ~mid of following month
    "FEDRATE": ("DFF", "daily"),      # published next business day
}


def with_backoff(fn: Callable[[], T], attempts: int = 4, base: float = 1.5) -> T:
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - upstream errors are heterogeneous
            last = exc
            if i == attempts - 1:
                break
            wait = base ** i
            log.warning("upstream call failed (%s); retrying in %.1fs", exc, wait)
            time.sleep(wait)
    raise RuntimeError(f"upstream failed after {attempts} attempts: {last}")


def _yf():
    try:
        import yfinance as yf  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("yfinance is not installed (pip install yfinance)") from exc
    return yf


def _utc_index(idx: pd.DatetimeIndex, daily: bool) -> pd.DatetimeIndex:
    if daily:
        # A daily bar is stamped at local midnight of its exchange. Keep that calendar
        # date: converting to UTC first moves London summer bars (USD/INR) a day back,
        # which would show the model tomorrow's rate.
        return idx.tz_localize(None).normalize().tz_localize("UTC")
    return idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")


def yahoo_history(ticker: str, period: str, interval: str = "1d", attempts: int = 4) -> pd.DataFrame:
    yf = _yf()

    def call() -> pd.DataFrame:
        df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
        if df is None or df.empty:
            raise RuntimeError(f"no rows for {ticker}")
        return df

    df = with_backoff(call, attempts)
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna(subset=["close"])
    df.index = _utc_index(pd.DatetimeIndex(df.index), daily=interval == "1d")
    df = df[~df.index.duplicated(keep="last")]
    return df.astype(float)


def yahoo_last_price(ticker: str) -> float:
    yf = _yf()
    t = yf.Ticker(ticker)
    try:
        price = float(t.fast_info["last_price"])
        if price > 0:
            return price
    except Exception:  # noqa: BLE001
        pass
    hist = t.history(period="1d", interval="1m")
    return float(hist["Close"].dropna().iloc[-1])


def fred_series(series_id: str) -> pd.DataFrame:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"

    def call() -> pd.DataFrame:
        r = httpx.get(url, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return pd.read_csv(io.StringIO(r.text))

    df = with_backoff(call)
    df.columns = ["period_date", "value"]
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna()
    df["period_date"] = pd.to_datetime(df["period_date"]).dt.tz_localize("UTC")
    return df.set_index("period_date")


def release_timestamp(code: str, period: pd.Timestamp) -> pd.Timestamp:
    """Approximate when a macro print became public (prevents look-ahead bias)."""
    if code == "CPI":
        # BLS publishes CPI for month M around the 13th of month M+1, 08:30 ET.
        nxt = (period + pd.offsets.MonthBegin(1)).normalize()
        return nxt + timedelta(days=12, hours=12, minutes=30)
    if code == "FEDRATE":
        return (period + pd.offsets.BDay(1)).normalize() + timedelta(hours=13)
    if code == "US10Y":
        return period.normalize() + timedelta(hours=21)  # end-of-day close
    return period
