"""Market endpoints: live spot, OHLCV history, macro snapshot, converter."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..cache import cache
from ..db import get_db
from ..data.ingest import cpi_yoy, current_source
from ..models import MacroIndicator, MarketPrice
from ..schemas import iso
from ..security import rate_limit
from ..services import conversion
from ..services.ticker import ticker

router = APIRouter(prefix="/prices", tags=["prices"])


@router.get("/live")
def live() -> dict:
    """Latest XAU/USD, USD/INR, 24h change and INR per 10g (24K/22K/18K). 5s TTL."""
    snap = cache.get_json("assay:live")
    if snap:
        return snap
    snap = ticker.snapshot() or cache.get_json("spot:latest")
    if not snap:
        raise HTTPException(503, "Live prices are starting up. Retry in a few seconds.")
    cache.set_json("assay:live", snap, ttl=5)
    return snap


@router.get("/history", dependencies=[Depends(rate_limit("history", 120, 60))])
def history(
    symbol: Literal["XAUUSD", "XAGUSD", "USDINR", "DXY", "SPX", "WTI"] = "XAUUSD",
    interval: Literal["1m", "1h", "1d"] = "1d",
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(1500, ge=10, le=5000),
    db: Session = Depends(get_db),
) -> dict:
    # Only the plain daily series is cached: arbitrary date ranges would each need their own copy.
    key = f"assay:hist:{symbol}:{limit}" if interval == "1d" and not start and not end else None
    if key and (hit := cache.get_json(key)):
        return hit
    q = select(MarketPrice).where(MarketPrice.symbol == symbol, MarketPrice.interval == interval)
    if start:
        q = q.where(MarketPrice.time >= start)
    if end:
        q = q.where(MarketPrice.time <= end)
    rows = db.scalars(q.order_by(MarketPrice.time.desc()).limit(limit)).all()[::-1]
    out = {
        "symbol": symbol,
        "interval": interval,
        "data_source": current_source(db),
        "candles": [
            {"time": iso(r.time), "open": round(r.open, 4), "high": round(r.high, 4), "low": round(r.low, 4),
             "close": round(r.close, 4), "volume": r.volume}
            for r in rows
        ],
    }
    if key:
        cache.set_json(key, out, ttl=300)
    return out


@router.get("/macro")
def macro(db: Session = Depends(get_db)) -> dict:
    """Latest value and change for each macro driver tracked by the model."""
    if hit := cache.get_json("assay:macro"):
        return hit
    items = []
    labels = {"DXY": "US dollar index", "XAGUSD": "Silver", "WTI": "Crude oil (WTI)", "SPX": "S&P 500",
              "USDINR": "USD/INR"}
    for sym, label in labels.items():
        rows = db.scalars(select(MarketPrice).where(MarketPrice.symbol == sym, MarketPrice.interval == "1d")
                          .order_by(MarketPrice.time.desc()).limit(6)).all()
        if len(rows) >= 6:
            items.append({"code": sym, "label": label, "value": rows[0].close, "unit": "",
                          "change_1d_pct": (rows[0].close / rows[1].close - 1) * 100,
                          "change_5d_pct": (rows[0].close / rows[5].close - 1) * 100,
                          "as_of": iso(rows[0].time)})
    now = datetime.now(timezone.utc)
    for code, label in (("US10Y", "US 10Y yield"), ("FEDRATE", "Fed funds rate"), ("CPI", "US CPI index")):
        rows = db.scalars(select(MacroIndicator).where(MacroIndicator.indicator_code == code,
                                                       MacroIndicator.released_at <= now)
                          .order_by(MacroIndicator.released_at.desc()).limit(26)).all()
        if len(rows) >= 6:
            if code == "CPI":
                yoy = cpi_yoy({r.period_date: r.value for r in rows})
                if latest := next((r for r in rows if r.period_date in yoy), None):
                    items.append({"code": "CPI_YOY", "label": "US CPI inflation (YoY)",
                                  "value": yoy[latest.period_date], "unit": "%",
                                  "change_1d_pct": None, "change_5d_pct": None,
                                  "as_of": latest.period_date.isoformat(), "released_at": iso(latest.released_at)})
                continue
            items.append({"code": code, "label": label, "value": rows[0].value, "unit": "%",
                          "change_1d_bp": (rows[0].value - rows[1].value) * 100,
                          "change_5d_bp": (rows[0].value - rows[5].value) * 100,
                          "as_of": rows[0].period_date.isoformat()})
    out = {"items": items, "data_source": current_source(db)}
    cache.set_json("assay:macro", out, ttl=300)
    return out


@router.get("/convert")
def convert(
    usd_per_oz: float | None = Query(None, gt=0),
    usdinr: float | None = Query(None, gt=0),
    duty_pct: float | None = Query(None, ge=0, le=50),
    gst_pct: float | None = Query(None, ge=0, le=30),
    premium_pct: float | None = Query(None, ge=-20, le=20),
) -> dict:
    """INR per 10g for each purity, with overridable duty/GST/premium assumptions."""
    snap = ticker.snapshot()
    g = usd_per_oz or snap.get("xauusd")
    fx = usdinr or snap.get("usdinr")
    if not g or not fx:
        raise HTTPException(503, "Live prices are starting up. Retry in a few seconds.")
    a = conversion.assumptions()
    args = dict(duty_pct=duty_pct, gst_pct=gst_pct, premium_pct=premium_pct)
    per10 = {k: round(conversion.inr_per_10g(g, fx, k, **args), 2) for k in conversion.PURITY}
    return {
        "usd_per_oz": g, "usdinr": fx,
        "usd_per_gram": g / conversion.TROY_OUNCE_G,
        "inr_per_10g": per10,
        "inr_per_gram": {k: round(v / 10, 2) for k, v in per10.items()},
        "assumptions": {
            **a,
            "import_duty_pct": a["import_duty_pct"] if duty_pct is None else duty_pct,
            "gst_pct": a["gst_pct"] if gst_pct is None else gst_pct,
            "local_premium_pct": a["local_premium_pct"] if premium_pct is None else premium_pct,
        },
        "as_of": datetime.now(timezone.utc).isoformat(),
    }
