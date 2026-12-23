"""Leak-free feature engineering (blueprint section 3.2).

Every feature at row *t* uses only information available at the decision time
of *t* (the daily close). Macro prints are joined on their **release
timestamp**, not their reference period, via `merge_asof(direction="backward")`.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..data.ingest import cpi_yoy
from ..models import MacroIndicator, MarketPrice

DECISION_OFFSET = pd.Timedelta(hours=21, minutes=30)  # after COMEX settlement, UTC

FEATURE_GROUPS: dict[str, str] = {
    "dxy": "US dollar (DXY)",
    "us10y": "US 10Y Treasury yield",
    "real_yield": "Real yields",
    "fed": "Fed funds rate",
    "cpi": "Inflation (CPI)",
    "sma": "Trend (moving averages)",
    "ema": "Trend (moving averages)",
    "rsi": "Momentum (RSI / MACD)",
    "macd": "Momentum (RSI / MACD)",
    "ret": "Recent gold returns",
    "range": "Recent gold returns",
    "vol": "Volatility regime",
    "bb": "Volatility regime",
    "atr": "Volatility regime",
    "xag": "Silver",
    "gsr": "Silver",
    "wti": "Crude oil (WTI)",
    "spx": "Equities (S&P 500)",
    "usdinr": "Rupee (USD/INR)",
    "dow": "Calendar & Indian demand",
    "month": "Calendar & Indian demand",
    "festive": "Calendar & Indian demand",
    "wedding": "Calendar & Indian demand",
}


def group_of(feature: str) -> str:
    for prefix, label in FEATURE_GROUPS.items():
        if feature.startswith(prefix):
            return label
    return "Other"


# --------------------------------------------------------------------------- loading
def load_market_frame(db: Session) -> pd.DataFrame:
    """Wide daily frame: gold OHLCV + other closes + point-in-time macro columns."""
    rows = db.execute(
        select(MarketPrice.symbol, MarketPrice.time, MarketPrice.open, MarketPrice.high,
               MarketPrice.low, MarketPrice.close, MarketPrice.volume)
        .where(MarketPrice.interval == "1d")
    ).all()
    if not rows:
        raise RuntimeError("no market data — run the backfill first")
    raw = pd.DataFrame(rows, columns=["symbol", "time", "open", "high", "low", "close", "volume"])
    raw["time"] = pd.to_datetime(raw["time"], utc=True).dt.normalize()

    gold = raw[raw.symbol == "XAUUSD"].set_index("time").sort_index()
    df = gold[["open", "high", "low", "close", "volume"]].copy()
    for sym, col in (("XAGUSD", "xag"), ("USDINR", "usdinr"), ("DXY", "dxy"), ("SPX", "spx"), ("WTI", "wti")):
        s = raw[raw.symbol == sym].set_index("time")["close"].sort_index()
        if len(s) > 200:
            df[col] = s.reindex(df.index).ffill()  # ffill only uses the past

    macro = db.execute(
        select(MacroIndicator.indicator_code, MacroIndicator.period_date,
               MacroIndicator.released_at, MacroIndicator.value)
    ).all()
    mdf = pd.DataFrame(macro, columns=["code", "period", "released_at", "value"])
    if not mdf.empty:
        mdf["released_at"] = pd.to_datetime(mdf["released_at"], utc=True)
        mdf["period"] = pd.to_datetime(mdf["period"])
        cpi = mdf[mdf.code == "CPI"].sort_values("period").copy()
        if len(cpi) > 13:
            cpi["value"] = cpi["period"].dt.date.map(cpi_yoy(dict(zip(cpi["period"].dt.date, cpi["value"]))))
            mdf = pd.concat([mdf[mdf.code != "CPI"], cpi.assign(code="CPI_YOY").dropna()])
    df = df.reset_index().rename(columns={"time": "date"})
    df["decision_time"] = df["date"] + DECISION_OFFSET
    for code, col in (("US10Y", "us10y"), ("FEDRATE", "fedrate"), ("CPI_YOY", "cpi_yoy")):
        sub = mdf[mdf.code == code][["released_at", "value"]].sort_values("released_at") if not mdf.empty else None
        if sub is None or len(sub) < 10:
            continue
        df = pd.merge_asof(
            df.sort_values("decision_time"), sub.rename(columns={"value": col}),
            left_on="decision_time", right_on="released_at", direction="backward",
        ).drop(columns=["released_at"])
    return df.set_index("date").drop(columns=["decision_time"]).sort_index()


# --------------------------------------------------------------------------- indicators
def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    lr = np.log(c).diff()
    f = pd.DataFrame(index=df.index)

    for k in (1, 2, 3, 5, 10, 21):
        f[f"ret_{k}"] = np.log(c / c.shift(k))
    f["vol_10"] = lr.rolling(10).std()
    f["vol_21"] = lr.rolling(21).std()
    for n in (7, 21, 50, 200):
        f[f"sma_{n}_gap"] = c / c.rolling(n).mean() - 1
    for n in (7, 21, 50):
        f[f"ema_{n}_gap"] = c / c.ewm(span=n, adjust=False).mean() - 1
    f["ema_cross_7_21"] = c.ewm(span=7, adjust=False).mean() / c.ewm(span=21, adjust=False).mean() - 1
    f["rsi_14"] = _rsi(c)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    macd = (ema12 - ema26) / c
    f["macd"] = macd
    f["macd_hist"] = macd - macd.ewm(span=9, adjust=False).mean()
    sma20, sd20 = c.rolling(20).mean(), c.rolling(20).std()
    f["bb_width"] = 4 * sd20 / sma20
    f["bb_pos"] = (c - sma20) / (2 * sd20)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - c.shift()).abs(), (df["low"] - c.shift()).abs()], axis=1).max(axis=1)
    f["atr_14"] = tr.rolling(14).mean() / c
    lo20, hi20 = c.rolling(20).min(), c.rolling(20).max()
    f["range_pos_20"] = (c - lo20) / (hi20 - lo20).replace(0, np.nan)

    if "dxy" in df:
        f["dxy_ret_1"] = np.log(df["dxy"] / df["dxy"].shift(1))
        f["dxy_mom_5"] = np.log(df["dxy"] / df["dxy"].shift(5))
        f["dxy_mom_21"] = np.log(df["dxy"] / df["dxy"].shift(21))
    if "usdinr" in df:
        f["usdinr_ret_5"] = np.log(df["usdinr"] / df["usdinr"].shift(5))
    if "xag" in df:
        f["xag_ret_5"] = np.log(df["xag"] / df["xag"].shift(5))
        gsr = c / df["xag"]
        f["gsr_z_63"] = (gsr - gsr.rolling(63).mean()) / gsr.rolling(63).std()
    if "wti" in df:
        f["wti_ret_5"] = np.log(df["wti"] / df["wti"].shift(5))
    if "spx" in df:
        f["spx_ret_5"] = np.log(df["spx"] / df["spx"].shift(5))
        f["spx_ret_21"] = np.log(df["spx"] / df["spx"].shift(21))
    if "us10y" in df:
        f["us10y_level"] = df["us10y"]
        f["us10y_chg_1"] = df["us10y"].diff(1)
        f["us10y_chg_5"] = df["us10y"].diff(5)
        if "cpi_yoy" in df:
            ry = df["us10y"] - df["cpi_yoy"]
            f["real_yield"] = ry
            f["real_yield_chg_21"] = ry.diff(21)
    if "fedrate" in df:
        f["fedrate_level"] = df["fedrate"]
        f["fedrate_chg_63"] = df["fedrate"].diff(63)
    if "cpi_yoy" in df:
        f["cpi_yoy"] = df["cpi_yoy"]

    idx = f.index
    f["dow"] = idx.dayofweek
    f["month"] = idx.month
    doy = idx.dayofyear
    # Dhanteras/Diwali (~mid Oct–mid Nov) and Akshaya Tritiya (~mid Apr–mid May)
    f["festive_window"] = (((doy >= 288) & (doy <= 320)) | ((doy >= 105) & (doy <= 136))).astype(int)
    f["wedding_season"] = idx.month.isin([11, 12, 1, 2]).astype(int)
    return f.replace([np.inf, -np.inf], np.nan)


def target_index(dates: pd.DatetimeIndex, horizon_days: int) -> np.ndarray:
    """Row index of the first session on/after date + horizon (calendar days)."""
    pos = dates.searchsorted(dates + pd.Timedelta(days=horizon_days), side="left")
    return np.where(pos < len(dates), pos, -1)


def build_dataset(df: pd.DataFrame, horizon_days: int) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Returns (X, y, target_pos). y is the forward log return; NaN where unknown."""
    X = build_features(df)
    pos = target_index(df.index, horizon_days)
    close = df["close"].to_numpy()
    fwd = np.full(len(df), np.nan)
    ok = pos >= 0
    fwd[ok] = np.log(close[pos[ok]] / close[ok])
    y = pd.Series(fwd, index=df.index, name=f"fwd_logret_{horizon_days}d")
    tp = pd.Series(pos, index=df.index)
    warm = X.notna().mean(axis=1) > 0.9
    X = X[warm]
    return X, y.loc[X.index], tp.loc[X.index]
