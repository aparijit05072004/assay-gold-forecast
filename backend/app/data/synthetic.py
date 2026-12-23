"""Deterministic synthetic market used when real data providers are unreachable.

The generator produces a joint path for gold, silver, the dollar index, USD/INR,
crude, the S&P 500, US 10Y yields, the Fed funds rate and CPI. Gold reacts to
*lagged* dollar and real-yield moves, so the feature pipeline has genuine but
modest signal to learn — the same structure seen in the real market, without
pretending to be real prices. Every response from the API is labelled with the
data source so synthetic numbers are never mistaken for market data.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

GOLD_ANCHOR = 4180.0   # final synthetic XAU/USD close
USDINR_ANCHOR = 89.6   # final synthetic USD/INR close


def _business_days(years: int, end: date) -> pd.DatetimeIndex:
    start = end - timedelta(days=int(365.25 * years))
    return pd.bdate_range(start=start, end=end, tz="UTC")


def generate(years: int = 12, end: date | None = None, seed: int = 7) -> dict[str, pd.DataFrame]:
    """Return {symbol: OHLCV frame} for market symbols plus macro frames."""
    end = end or date.today()
    idx = _business_days(years, end)
    n = len(idx)
    rng = np.random.default_rng(seed)

    # --- Rates & macro --------------------------------------------------------
    us10y = np.empty(n)
    us10y[0] = 2.3
    for t in range(1, n):  # mean-reverting with slow-moving regime level
        level = 2.6 + 1.4 * np.sin(t / 900.0)
        us10y[t] = us10y[t - 1] + 0.004 * (level - us10y[t - 1]) + rng.normal(0, 0.045)
    us10y = np.clip(us10y, 0.4, 6.5)

    months = pd.period_range(idx[0].tz_localize(None).to_period("M"), idx[-1].tz_localize(None).to_period("M"), freq="M")
    cpi_yoy = 2.2 + 2.6 * np.exp(-((np.arange(len(months)) - len(months) * 0.62) ** 2) / 140.0)
    cpi_yoy += rng.normal(0, 0.18, len(months))
    cpi_index = 240.0 * np.cumprod(1 + cpi_yoy / 1200.0)

    fed = np.zeros(n)
    for t in range(1, n):
        target = max(0.1, us10y[t] - 0.6 + 0.35 * (cpi_yoy[min(len(months) - 1, t // 21)] - 2.5))
        step = 0.25 if target - fed[t - 1] > 0.3 else (-0.25 if fed[t - 1] - target > 0.3 else 0.0)
        fed[t] = fed[t - 1] + (step if t % 31 == 0 else 0.0)
    fed = np.clip(fed, 0.08, 6.0)

    # --- FX & risk assets -----------------------------------------------------
    d_dxy = rng.normal(0.00003, 0.0042, n)
    dxy = 95.0 * np.exp(np.cumsum(d_dxy))
    d_inr = 0.00012 + 0.25 * d_dxy + rng.normal(0, 0.0028, n)
    d_spx = 0.00038 + rng.standard_t(4, n) * 0.0072
    d_oil = 0.4 * d_spx + rng.standard_t(4, n) * 0.017

    # --- Gold: lagged reaction to dollar & real-yield shocks -------------------
    d_y = np.diff(us10y, prepend=us10y[0])
    real_yield = us10y - np.repeat(cpi_yoy, 23)[:n]
    regime = np.sin(np.arange(n) / 260.0) * 0.00028
    vol = 0.0085 * (1 + 0.6 * np.abs(np.sin(np.arange(n) / 180.0)))
    d_gold = (
        0.00035
        + regime
        - 0.55 * np.roll(d_dxy, 1)
        - 0.010 * np.roll(d_y, 1)
        - 0.00012 * (real_yield - real_yield.mean())
        + rng.normal(0, 1, n) * vol
    )
    d_gold[0] = 0.0
    # momentum persistence (weak autocorrelation as observed in gold trends)
    for t in range(2, n):
        d_gold[t] += 0.06 * d_gold[t - 1]
    d_silver = 1.35 * d_gold + rng.normal(0, 0.011, n)

    def path(d: np.ndarray, anchor: float) -> np.ndarray:
        p = np.exp(np.cumsum(d))
        return anchor * p / p[-1]

    closes = {
        "XAUUSD": path(d_gold, GOLD_ANCHOR),
        "XAGUSD": path(d_silver, GOLD_ANCHOR / 82.0),
        "DXY": dxy * (99.0 / dxy[-1]),
        "USDINR": path(d_inr, USDINR_ANCHOR),
        "SPX": path(d_spx, 6650.0),
        "WTI": path(d_oil, 64.0),
    }
    vols = {"XAUUSD": 180_000, "XAGUSD": 60_000, "DXY": 0, "USDINR": 0, "SPX": 2.4e9, "WTI": 320_000}

    out: dict[str, pd.DataFrame] = {}
    for sym, close in closes.items():
        prev = np.concatenate([[close[0]], close[:-1]])
        gap = rng.normal(0, 0.0012, n)
        open_ = prev * (1 + gap)
        wig = np.abs(rng.normal(0, 0.0045, n))
        high = np.maximum(open_, close) * (1 + wig)
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.0045, n)))
        volume = vols[sym] * (1 + np.abs(rng.normal(0, 0.35, n))) if vols[sym] else np.zeros(n)
        out[sym] = pd.DataFrame(
            {"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx
        )

    out["__US10Y"] = pd.DataFrame({"value": us10y}, index=idx)
    out["__FEDRATE"] = pd.DataFrame({"value": fed}, index=idx)
    out["__CPI"] = pd.DataFrame(
        {"value": cpi_index}, index=months.to_timestamp(how="start").tz_localize("UTC")
    )
    return out


def intraday_from_daily(daily: pd.DataFrame, days: int = 60, seed: int = 11) -> pd.DataFrame:
    """Hourly bars via a Brownian bridge between each daily open and close."""
    rng = np.random.default_rng(seed)
    rows = []
    for ts, bar in daily.tail(days).iterrows():
        steps = 23
        w = np.cumsum(rng.normal(0, 1, steps))
        bridge = w - np.linspace(0, 1, steps) * w[-1]
        span = max(bar.high - bar.low, 1e-9)
        path = np.linspace(bar.open, bar.close, steps) + bridge / (np.abs(bridge).max() + 1e-9) * span * 0.45
        path = np.clip(path, bar.low, bar.high)
        prev = bar.open
        for h in range(steps):
            c = float(path[h])
            o = prev
            jitter = span * 0.05 * abs(rng.normal())
            rows.append(
                {
                    "time": ts + pd.Timedelta(hours=h),
                    "open": o,
                    "high": min(bar.high, max(o, c) + jitter),
                    "low": max(bar.low, min(o, c) - jitter),
                    "close": c,
                    "volume": bar.volume / steps,
                }
            )
            prev = c
    return pd.DataFrame(rows).set_index("time")
