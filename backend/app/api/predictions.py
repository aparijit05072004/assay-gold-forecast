"""Forecast endpoints: latest multi-horizon quantiles, accuracy ledger, model registry."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..cache import cache
from ..config import get_settings
from ..db import get_db
from ..data.ingest import current_source
from ..ml.engine import summarize_drivers
from ..models import ModelRegistry, Prediction, PredictionEval
from ..pipeline.daily import STATE, drift_check
from ..schemas import iso
from ..services import conversion
from ..services.ticker import ticker

router = APIRouter(tags=["predictions"])


def _fx() -> float:
    return ticker.prices.get("USDINR") or 0.0


@router.get("/predictions/latest")
def latest(db: Session = Depends(get_db)) -> dict:
    """Active 1D / 7D / 30D forecasts (P10 / P50 / P90) plus top SHAP drivers."""
    if hit := cache.get_json("assay:pred:latest"):
        return hit
    out = []
    for h in get_settings().horizons:
        p = db.scalars(
            select(Prediction).where(Prediction.horizon_days == h, Prediction.is_backfill.is_(False))
            .order_by(Prediction.as_of_date.desc())
        ).first()
        if not p:
            continue
        reg = db.get(ModelRegistry, p.model_id)
        fx = _fx()
        ens = (reg.metrics_json or {}).get("ensemble", {}) if reg else {}
        drivers = p.shap_drivers_json or []
        out.append({
            "horizon_days": h,
            "as_of_date": p.as_of_date.isoformat(),
            "target_date": p.target_date.isoformat(),
            "generated_at": iso(p.generated_at),
            "base_price": p.base_price,
            "p10": p.p10_price, "p50": p.p50_price, "p90": p.p90_price,
            "expected_change_pct": (p.p50_price / p.base_price - 1) * 100,
            "band_width_pct": (p.p90_price - p.p10_price) / p.base_price * 100,
            "bias": "bullish" if p.p50_price > p.base_price * 1.001 else
                    ("bearish" if p.p50_price < p.base_price * 0.999 else "neutral"),
            "inr_per_10g_24k": {
                k: conversion.inr_per_10g(getattr(p, f"{k}_price"), fx, "24K") if fx else None
                for k in ("p10", "p50", "p90")
            },
            "drivers": drivers,
            "driver_summary": summarize_drivers(drivers),
            "model": {"id": reg.id, "name": reg.model_name, "version": reg.version,
                      "trained_at": iso(reg.trained_at),
                      "weight": (reg.metrics_json or {}).get("weight_model"),
                      "backtest": {k: ens.get(k) for k in ("mae", "mape", "directional_accuracy",
                                                           "coverage_p10_p90", "n")}} if reg else None,
        })
    if not out:
        raise HTTPException(503, STATE.get("message") or "Models are still training. Retry shortly.")
    res = {"forecasts": out, "data_source": current_source(db),
           "disclaimer": "Statistical estimates for information and education only — not investment advice."}
    if _fx():  # don't keep a copy made before the rupee rate was loaded
        cache.set_json("assay:pred:latest", res, ttl=300)
    return res


def _summary(rows: list[tuple[Prediction, PredictionEval]]) -> dict:
    if not rows:
        return {"n": 0}
    pe = np.array([e.pct_error for _, e in rows])
    ae = np.array([e.abs_error for _, e in rows])
    return {
        "n": len(rows),
        "mae": float(ae.mean()),
        "mape": float(np.abs(pe).mean()),
        "rmse": float(np.sqrt((ae ** 2).mean())),
        "directional_accuracy": float(np.mean([e.direction_correct for _, e in rows]) * 100),
        "band_coverage": float(np.mean([e.within_band for _, e in rows]) * 100),
        "bias_pct": float(pe.mean()),
    }


@router.get("/predictions/accuracy")
def accuracy(horizon: int | None = Query(None), db: Session = Depends(get_db)) -> dict:
    """Rolling 30/90-day MAE, MAPE, directional accuracy and the predicted-vs-actual series."""
    if horizon is not None and horizon not in get_settings().horizons:
        raise HTTPException(422, f"Horizon must be one of {get_settings().horizons}.")
    key = f"assay:pred:acc:{horizon}"
    if hit := cache.get_json(key):
        return hit
    horizons = [horizon] if horizon else get_settings().horizons
    result = []
    for h in horizons:
        rows = db.execute(
            select(Prediction, PredictionEval).join(PredictionEval)
            .where(Prediction.horizon_days == h).order_by(Prediction.target_date)
        ).all()
        if not rows:
            result.append({"horizon_days": h, "rolling_30d": {"n": 0}, "rolling_90d": {"n": 0},
                           "all_time": {"n": 0}, "series": []})
            continue
        last_target = rows[-1][0].target_date
        w30 = [r for r in rows if r[0].target_date > last_target - timedelta(days=30)]
        w90 = [r for r in rows if r[0].target_date > last_target - timedelta(days=90)]
        result.append({
            "horizon_days": h,
            "rolling_30d": _summary(w30),
            "rolling_90d": _summary(w90),
            "all_time": _summary(rows),
            "series": [
                {"as_of_date": p.as_of_date.isoformat(), "target_date": p.target_date.isoformat(),
                 "base": p.base_price, "p10": p.p10_price, "p50": p.p50_price, "p90": p.p90_price,
                 "actual": e.actual_close, "pct_error": e.pct_error, "direction_correct": e.direction_correct,
                 "within_band": e.within_band, "backfill": p.is_backfill}
                for p, e in rows
            ],
        })
    pending = db.scalars(
        select(Prediction).outerjoin(PredictionEval).where(PredictionEval.prediction_id.is_(None))
        .order_by(Prediction.target_date)
    ).all()
    res = {
        "horizons": result,
        "pending": [{"horizon_days": p.horizon_days, "as_of_date": p.as_of_date.isoformat(),
                     "target_date": p.target_date.isoformat(), "p10": p.p10_price, "p50": p.p50_price,
                     "p90": p.p90_price, "base": p.base_price} for p in pending],
        "drift": drift_check(db),
        "notes": "Rows marked Backtest are genuine walk-forward out-of-sample forecasts produced when the "
                 "model was first trained. Rows marked Live were made by the daily pipeline and scored when "
                 "their target date closed.",
        "data_source": current_source(db),
    }
    cache.set_json(key, res, ttl=300)
    return res


@router.get("/models")
def models(db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(ModelRegistry).order_by(ModelRegistry.trained_at.desc()).limit(30)).all()
    return {"models": [
        {"id": r.id, "model_name": r.model_name, "version": r.version, "horizon_days": r.horizon_days,
         "is_production": r.is_production, "trained_at": iso(r.trained_at),
         "train_end": r.train_end.isoformat() if r.train_end else None, "metrics": r.metrics_json,
         "features": (r.params_json or {}).get("features", []), "artifact_uri": r.artifact_uri}
        for r in rows
    ]}
