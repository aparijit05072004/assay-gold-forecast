"""Idempotent ingestion: historical backfill, daily incremental loads and quality checks."""
from __future__ import annotations

import logging
import zlib
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..market_clock import last_settled_session
from ..models import (
    MacroIndicator,
    MarketPrice,
    ModelRegistry,
    PipelineRun,
    Prediction,
    PredictionEval,
    utcnow,
)
from . import sources, synthetic

log = logging.getLogger("assay.ingest")
MARKET_SYMBOLS = ["XAUUSD", "XAGUSD", "USDINR", "DXY", "SPX", "WTI"]
MACRO_CODES = ["US10Y", "FEDRATE", "CPI"]


# --------------------------------------------------------------------------- upserts
def _insert(db: Session):
    return pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert


def upsert_bars(db: Session, symbol: str, interval: str, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = [
        {
            "symbol": symbol,
            "interval": interval,
            "time": ts.to_pydatetime(),
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": float(r.volume) if not pd.isna(r.volume) else 0.0,
        }
        for ts, r in df.iterrows()
    ]
    ins = _insert(db)
    for chunk in range(0, len(rows), 2000):
        stmt = ins(MarketPrice).values(rows[chunk : chunk + 2000])
        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol", "interval", "time"],
            set_={k: getattr(stmt.excluded, k) for k in ("open", "high", "low", "close", "volume")},
        )
        db.execute(stmt)
    return len(rows)


def upsert_macro(db: Session, code: str, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = [
        {
            "indicator_code": code,
            "period_date": ts.date(),
            "released_at": sources.release_timestamp(code, ts).to_pydatetime(),
            "value": float(v),
        }
        for ts, v in df["value"].items()
    ]
    ins = _insert(db)
    for chunk in range(0, len(rows), 2000):
        stmt = ins(MacroIndicator).values(rows[chunk : chunk + 2000])
        stmt = stmt.on_conflict_do_update(
            index_elements=["indicator_code", "period_date"],
            set_={"value": stmt.excluded.value, "released_at": stmt.excluded.released_at},
        )
        db.execute(stmt)
    return len(rows)


# --------------------------------------------------------------------------- state
def current_source(db: Session) -> str:
    run = db.scalars(
        select(PipelineRun)
        .where(PipelineRun.kind == "backfill", PipelineRun.status == "success")
        .order_by(PipelineRun.id.desc())
    ).first()
    return (run.detail_json or {}).get("source", "unknown") if run else "none"


def cpi_yoy(index_by_month: dict[date, float]) -> dict[date, float]:
    """Year-over-year change matched on the calendar month.

    Months are sometimes never published, so counting twelve rows back would
    silently compare against the wrong month.
    """
    out = {}
    for d, v in index_by_month.items():
        prior = index_by_month.get(d.replace(year=d.year - 1))
        if prior:
            out[d] = (v / prior - 1) * 100
    return out


def settled(df: pd.DataFrame) -> pd.DataFrame:
    """Drop daily bars whose session is still trading; their "close" is only the latest price."""
    return df[df.index.date <= last_settled_session()]


def upgrade_to_real(db: Session) -> bool:
    """Leave the synthetic fallback once real data is reachable.

    Synthetic prices, models and forecasts are deleted because they cannot be
    mixed with real ones. Accounts and alerts are kept.
    """
    if get_settings().data_source not in ("auto", "yfinance") or current_source(db) != "synthetic":
        return False
    try:
        sources.yahoo_history(sources.YAHOO_TICKERS["XAUUSD"], "5d", attempts=1)
    except Exception as exc:  # noqa: BLE001
        log.info("real data still unavailable, staying on the synthetic market: %s", exc)
        return False
    log.warning("Real data is reachable: replacing the synthetic market, its models and its forecasts.")
    for model in (PredictionEval, Prediction, ModelRegistry, MarketPrice, MacroIndicator):
        db.execute(delete(model))
    db.commit()
    return True


def has_history(db: Session) -> bool:
    n = db.scalar(
        select(func.count()).select_from(MarketPrice).where(
            MarketPrice.symbol == "XAUUSD", MarketPrice.interval == "1d"
        )
    )
    return bool(n and n > 500)


# --------------------------------------------------------------------------- backfill
def backfill(db: Session, source: str | None = None) -> dict:
    settings = get_settings()
    source = source or settings.data_source
    run = PipelineRun(kind="backfill", status="running", detail_json={})
    db.add(run)
    db.commit()

    used = None
    detail: dict = {}
    if source in ("auto", "yfinance"):
        try:
            detail = _backfill_yahoo(db, settings.history_years)
            used = "yfinance"
        except Exception as exc:  # noqa: BLE001
            if source == "yfinance":
                run.status, run.finished_at = "failed", utcnow()
                run.detail_json = {"error": str(exc)}
                db.commit()
                raise
            log.warning("Real data unavailable (%s) — using synthetic market.", exc)
            detail["fallback_reason"] = str(exc)[:300]
            db.rollback()
    if used is None:
        detail.update(_backfill_synthetic(db, settings.history_years))
        used = "synthetic"

    detail["source"] = used
    detail["quality"] = quality_report(db)
    run.status, run.finished_at, run.detail_json = "success", utcnow(), detail
    db.commit()
    return detail


def _backfill_yahoo(db: Session, years: int) -> dict:
    counts: dict[str, int] = {}
    gold = settled(sources.yahoo_history(sources.YAHOO_TICKERS["XAUUSD"], f"{years}y"))
    counts["XAUUSD"] = upsert_bars(db, "XAUUSD", "1d", gold)
    try:
        counts["XAUUSD_1h"] = upsert_bars(
            db, "XAUUSD", "1h", sources.yahoo_history(sources.YAHOO_TICKERS["XAUUSD"], "60d", "1h")
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("hourly gold unavailable: %s", exc)
    for sym in MARKET_SYMBOLS[1:]:
        try:
            counts[sym] = upsert_bars(
                db, sym, "1d", settled(sources.yahoo_history(sources.YAHOO_TICKERS[sym], f"{years}y")))
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping %s: %s", sym, exc)
    try:
        tnx = settled(sources.yahoo_history(sources.YAHOO_MACRO["US10Y"], f"{years}y"))
        counts["US10Y"] = upsert_macro(db, "US10Y", tnx[["close"]].rename(columns={"close": "value"}))
    except Exception as exc:  # noqa: BLE001
        log.warning("skipping US10Y: %s", exc)
    for code, (series_id, _) in sources.FRED_SERIES.items():
        try:
            df = sources.fred_series(series_id)
            df = df[df.index >= df.index.max() - pd.Timedelta(days=365 * (years + 1))]
            counts[code] = upsert_macro(db, code, df)
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping %s: %s", code, exc)
    db.flush()
    return {"rows": counts}


def _backfill_synthetic(db: Session, years: int) -> dict:
    frames = synthetic.generate(years=years, end=last_settled_session())
    counts: dict[str, int] = {}
    for sym in MARKET_SYMBOLS:
        counts[sym] = upsert_bars(db, sym, "1d", frames[sym])
    counts["XAUUSD_1h"] = upsert_bars(db, "XAUUSD", "1h", synthetic.intraday_from_daily(frames["XAUUSD"]))
    for code in MACRO_CODES:
        counts[code] = upsert_macro(db, code, frames[f"__{code}"])
    db.flush()
    return {"rows": counts}


# --------------------------------------------------------------------------- incremental
def incremental(db: Session, live_close: dict[str, float] | None = None) -> dict:
    """Load bars that closed since the last run. Safe to call repeatedly (upserts)."""
    source = current_source(db)
    if source == "yfinance":
        counts = {}
        for sym in MARKET_SYMBOLS:
            try:
                counts[sym] = upsert_bars(
                    db, sym, "1d", settled(sources.yahoo_history(sources.YAHOO_TICKERS[sym], "1mo")))
            except Exception as exc:  # noqa: BLE001
                log.warning("incremental %s failed: %s", sym, exc)
        try:
            tnx = settled(sources.yahoo_history(sources.YAHOO_MACRO["US10Y"], "1mo"))
            counts["US10Y"] = upsert_macro(db, "US10Y", tnx[["close"]].rename(columns={"close": "value"}))
        except Exception as exc:  # noqa: BLE001
            log.warning("incremental US10Y failed: %s", exc)
        for code, (series_id, _) in sources.FRED_SERIES.items():
            try:
                counts[code] = upsert_macro(db, code, sources.fred_series(series_id).tail(60))
            except Exception as exc:  # noqa: BLE001
                log.warning("incremental %s failed: %s", code, exc)
        db.commit()
        return {"source": source, "rows": counts}
    return {"source": source, "rows": _extend_synthetic(db, live_close or {})}


def _extend_synthetic(db: Session, live_close: dict[str, float]) -> dict:
    """Continue the synthetic random walk up to the last settled session."""
    target = last_settled_session()
    counts: dict[str, int] = {}
    for sym in MARKET_SYMBOLS:
        last = db.scalars(
            select(MarketPrice)
            .where(MarketPrice.symbol == sym, MarketPrice.interval == "1d")
            .order_by(MarketPrice.time.desc())
        ).first()
        if not last:
            continue
        days = pd.bdate_range(last.time.date() + timedelta(days=1), target, tz="UTC")
        if len(days) == 0:
            continue
        price, rows = last.close, []
        for i, ts in enumerate(days):
            rng = np.random.default_rng(zlib.crc32(f"{sym}:{ts.date().isoformat()}".encode()))
            sigma = 0.0042 if sym in ("DXY", "USDINR") else 0.009
            close = price * float(np.exp(rng.normal(0.0002, sigma)))
            if i == len(days) - 1 and sym in live_close:
                close = live_close[sym]
            o = price * (1 + rng.normal(0, 0.001))
            rows.append(
                {"open": o, "high": max(o, close) * (1 + abs(rng.normal(0, 0.004))),
                 "low": min(o, close) * (1 - abs(rng.normal(0, 0.004))), "close": close,
                 "volume": last.volume}
            )
            price = close
        counts[sym] = upsert_bars(db, sym, "1d", pd.DataFrame(rows, index=days))
    for code in ("US10Y", "FEDRATE"):
        last = db.scalars(
            select(MacroIndicator).where(MacroIndicator.indicator_code == code)
            .order_by(MacroIndicator.period_date.desc())
        ).first()
        if not last:
            continue
        days = pd.bdate_range(last.period_date + timedelta(days=1), target, tz="UTC")
        if len(days):
            rng = np.random.default_rng(len(days) + last.period_date.toordinal())
            step = 0.04 if code == "US10Y" else 0.0
            vals = last.value + np.cumsum(rng.normal(0, step, len(days))) if step else np.full(len(days), last.value)
            counts[code] = upsert_macro(db, code, pd.DataFrame({"value": vals}, index=days))
    db.commit()
    return counts


# --------------------------------------------------------------------------- quality
def quality_report(db: Session) -> dict:
    """Basic automated data-quality checks on the gold daily series."""
    rows = db.execute(
        select(MarketPrice.time, MarketPrice.close)
        .where(MarketPrice.symbol == "XAUUSD", MarketPrice.interval == "1d")
        .order_by(MarketPrice.time)
    ).all()
    if not rows:
        return {"ok": False, "reason": "no gold rows"}
    s = pd.Series([r.close for r in rows], index=pd.DatetimeIndex([r.time for r in rows]))
    ret = np.log(s).diff().dropna()
    gaps = (s.index.to_series().diff().dt.days > 5).sum()
    return {
        "ok": bool((s > 0).all()),
        "rows": int(len(s)),
        "first": s.index[0].date().isoformat(),
        "last": s.index[-1].date().isoformat(),
        "non_positive": int((s <= 0).sum()),
        "calendar_gaps_gt_5d": int(gaps),
        "spikes_gt_8pct": int((ret.abs() > 0.08).sum()),
    }
