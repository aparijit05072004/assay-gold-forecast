"""Daily automated forecasting & evaluation pipeline (blueprint section 5).

1. Market-close ingestion        -> incremental()
2. Evaluate matured forecasts    -> evaluate_matured()
3. Feature refresh & inference   -> run_inference()
4. Cache invalidation & drift    -> cache.invalidate() + drift_check()

`bootstrap()` runs the first-time path: backfill -> walk-forward -> train ->
register -> backfilled out-of-sample ledger -> inference.
"""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..cache import cache
from ..config import get_settings
from ..db import session_scope
from ..data import ingest
from ..ml import engine as eng
from ..ml.features import build_features, load_market_frame
from ..ml.tracking import log_run
from ..models import ModelRegistry, PipelineRun, Prediction, PredictionEval, utcnow

log = logging.getLogger("assay.pipeline")
MODEL_NAME = "lgbm-quantile-cqr-ensemble"
BACKFILL_LEDGER_ROWS = 160
DRIFT_MIN_ROWS = 10
RETRAIN_COOLDOWN_DAYS = 7  # a fresh model needs time before drift says anything about it
MAX_MODEL_AGE_DAYS = 30

_lock = threading.Lock()
STATE: dict = {"stage": "idle", "message": "", "progress": 0.0, "running": False, "last_error": None}


def _set(stage: str, message: str, progress: float) -> None:
    STATE.update(stage=stage, message=message, progress=round(progress, 2))
    log.info("[%s] %s", stage, message)


# --------------------------------------------------------------------------- helpers
def _close_open_runs(status: str, reason: str) -> None:
    """Only one pipeline runs at a time, so any row still "running" belongs to a dead one."""
    with session_scope() as db:
        db.execute(update(PipelineRun).where(PipelineRun.status == "running")
                   .values(status=status, finished_at=utcnow(), detail_json={"reason": reason[:300]}))


def _next_session(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def production_models(db: Session) -> dict[int, ModelRegistry]:
    rows = db.scalars(select(ModelRegistry).where(ModelRegistry.is_production.is_(True))).all()
    return {r.horizon_days: r for r in rows}


# --------------------------------------------------------------------------- training
def run_training(db: Session, reason: str = "scheduled") -> dict:
    s = get_settings()
    run = PipelineRun(kind="train", status="running", detail_json={"reason": reason})
    db.add(run)
    db.commit()
    df = load_market_frame(db)
    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
    summary = {}
    for i, h in enumerate(s.horizons):
        _set("training", f"Walk-forward backtest for the {h}-day horizon", 0.2 + 0.6 * i / len(s.horizons))
        wf = eng.walk_forward(df, h, s.backtest_days, s.backtest_step, s.calibration_days)
        _set("training", f"Fitting production quantile models ({h}-day)", 0.2 + 0.6 * (i + 0.7) / len(s.horizons))
        hm, out_dir = eng.train_production(df, h, wf, version)
        metrics = {
            "model": wf.metrics_model, "baseline": wf.metrics_baseline, "ensemble": wf.metrics_ensemble,
            "weight_model": round(wf.weight_model, 4), "conformal_qhat": round(wf.conformal_qhat, 6),
            "folds": wf.folds, "seconds": wf.seconds,
            "oos_start": wf.oos.index[0].date().isoformat(), "oos_end": wf.oos.index[-1].date().isoformat(),
        }
        for old in db.scalars(select(ModelRegistry).where(
                ModelRegistry.horizon_days == h, ModelRegistry.is_production.is_(True))):
            old.is_production = False
        reg = ModelRegistry(
            model_name=MODEL_NAME, version=version, horizon_days=h, metrics_json=metrics,
            params_json={"lgb": eng.LGB_PARAMS, "quantiles": list(eng.QUANTILES), "features": hm.feature_names},
            artifact_uri=str(out_dir), is_production=True, train_end=df.index[-1].date(),
        )
        db.add(reg)
        db.flush()
        _write_backfill_ledger(db, reg, wf)
        db.commit()
        log_run(f"{MODEL_NAME}-h{h}", {"horizon_days": h, "version": version, **eng.LGB_PARAMS},
                {f"ens_{k}": v for k, v in wf.metrics_ensemble.items()} |
                {f"base_{k}": v for k, v in wf.metrics_baseline.items()}, {"reason": reason})
        summary[h] = metrics
    run.status, run.finished_at, run.detail_json = "success", utcnow(), {"reason": reason, "version": version}
    db.commit()
    return {"version": version, "horizons": summary}


def _write_backfill_ledger(db: Session, reg: ModelRegistry, wf: eng.WalkForwardResult) -> None:
    """Store genuine walk-forward out-of-sample forecasts so the accuracy ledger has history."""
    existing = set(db.scalars(select(Prediction.as_of_date).where(Prediction.horizon_days == reg.horizon_days)))
    oos = wf.oos.tail(BACKFILL_LEDGER_ROWS)
    for d, r in oos.iterrows():
        if d.date() in existing:
            continue
        base = r.base
        p = Prediction(
            model_id=reg.id, generated_at=(d + pd.Timedelta(hours=22)).to_pydatetime(), as_of_date=d.date(),
            target_date=pd.Timestamp(r.target_date).date(), horizon_days=reg.horizon_days, base_price=base,
            p10_price=base * float(np.exp(r.lo)), p50_price=base * float(np.exp(r.ens50)),
            p90_price=base * float(np.exp(r.hi)), shap_drivers_json=[], is_backfill=True,
        )
        actual = base * float(np.exp(r.y))
        p.evaluation = PredictionEval(
            actual_close=actual, abs_error=abs(p.p50_price - actual),
            pct_error=(p.p50_price - actual) / actual * 100,
            direction_correct=bool(np.sign(r.ens50) == np.sign(r.y)),
            within_band=bool(p.p10_price <= actual <= p.p90_price),
        )
        db.add(p)


# --------------------------------------------------------------------------- inference
def run_inference(db: Session) -> dict:
    regs = production_models(db)
    if not regs:
        return {"skipped": "no production models"}
    df = load_market_frame(db)
    X = build_features(df)
    last_date = X.index[-1]
    X_row = X.iloc[[-1]]
    base = float(df["close"].iloc[-1])
    out = {}
    for h, reg in regs.items():
        hm = eng.load_horizon_model(reg.artifact_uri, h)
        pred = hm.predict(X_row)
        # The served median blends the model with a baseline, so only the model's share counts.
        # With no share, keep the raw view; the site labels it as not used in the forecast.
        drivers = eng.explain(pred["contrib"] * (hm.weight_model or 1.0), hm.feature_names, X_row)
        target = _next_session(last_date.date() + timedelta(days=h))
        row = db.scalars(select(Prediction).where(
            Prediction.horizon_days == h, Prediction.as_of_date == last_date.date())).first()
        if row is not None:  # issued forecasts are never rewritten; a new model starts at the next close
            continue
        row = Prediction(horizon_days=h, as_of_date=last_date.date())
        db.add(row)
        row.model_id, row.generated_at, row.target_date = reg.id, utcnow(), target
        row.base_price = base
        row.p10_price = base * float(np.exp(pred["lr_p10"]))
        row.p50_price = base * float(np.exp(pred["lr_p50"]))
        row.p90_price = base * float(np.exp(pred["lr_p90"]))
        row.shap_drivers_json = drivers
        row.is_backfill = False
        out[h] = {"p10": row.p10_price, "p50": row.p50_price, "p90": row.p90_price}
    db.commit()
    return {"as_of": last_date.date().isoformat(), "forecasts": out}


# --------------------------------------------------------------------------- evaluation & drift
def evaluate_matured(db: Session) -> int:
    df = load_market_frame(db)
    closes = df["close"]
    pending = db.scalars(select(Prediction).outerjoin(PredictionEval).where(PredictionEval.prediction_id.is_(None))).all()
    n = 0
    for p in pending:
        ts = pd.Timestamp(p.target_date, tz="UTC")
        hits = closes[closes.index >= ts]
        if hits.empty:
            continue
        actual = float(hits.iloc[0])
        db.add(PredictionEval(
            prediction_id=p.id, actual_close=actual, abs_error=abs(p.p50_price - actual),
            pct_error=(p.p50_price - actual) / actual * 100,
            direction_correct=bool(np.sign(p.p50_price - p.base_price) == np.sign(actual - p.base_price)),
            within_band=bool(p.p10_price <= actual <= p.p90_price),
        ))
        n += 1
    db.commit()
    return n


def drift_check(db: Session) -> dict:
    """Compare recent error with what the production model showed in its own backtest."""
    s = get_settings()
    cutoff = utcnow().date() - timedelta(days=30)
    regs = production_models(db)
    report = {}
    for h in s.horizons:
        rows = db.execute(select(PredictionEval.pct_error).join(Prediction).where(
            Prediction.horizon_days == h, Prediction.target_date >= cutoff)).scalars().all()
        mape = float(np.mean(np.abs(rows))) if rows else None
        expected = regs[h].metrics_json["ensemble"]["mape"] if h in regs else None
        threshold = round(expected * s.drift_ratio, 2) if expected else None
        enough = mape is not None and threshold is not None and len(rows) >= DRIFT_MIN_ROWS
        report[h] = {"rolling_30d_mape": mape, "threshold": threshold, "n": len(rows),
                     "drifted": bool(enough and mape > threshold)}
    return report


# --------------------------------------------------------------------------- orchestration
def bootstrap(force_train: bool = False) -> None:
    """First-run path. Safe to call on every startup: each step is idempotent."""
    if not _lock.acquire(blocking=False):
        return
    STATE.update(running=True, last_error=None)
    try:
        _close_open_runs("interrupted", "the process stopped before this run finished")
        with session_scope() as db:
            ingest.upgrade_to_real(db)
            if not ingest.has_history(db):
                _set("ingest", "Backfilling market and macro history", 0.05)
                ingest.backfill(db)
            else:
                _set("ingest", "Loading bars closed since the last run", 0.05)
                ingest.incremental(db)
            _set("evaluate", "Scoring matured forecasts", 0.15)
            evaluate_matured(db)
            if force_train or not production_models(db):
                run_training(db, reason="bootstrap" if not force_train else "manual")
            _set("inference", "Generating 1D / 7D / 30D forecasts", 0.9)
            run_inference(db)
            cache.invalidate("assay:")
        _set("ready", "Forecasts are up to date", 1.0)
    except Exception as exc:  # noqa: BLE001
        log.exception("bootstrap failed")
        STATE.update(stage="error", message=str(exc), last_error=str(exc))
        _close_open_runs("failed", str(exc))
    finally:
        STATE["running"] = False
        _lock.release()


def daily(live_close: dict[str, float] | None = None) -> dict:
    """Scheduled job: ingest -> evaluate -> (retrain on drift) -> infer -> invalidate."""
    if not _lock.acquire(blocking=False):
        return {"skipped": "pipeline already running"}
    STATE.update(running=True, last_error=None)
    result: dict = {}
    try:
        with session_scope() as db:
            run = PipelineRun(kind="daily", status="running", detail_json={})
            db.add(run)
            db.commit()
            _set("ingest", "Market-close ingestion", 0.1)
            result["ingest"] = ingest.incremental(db, live_close)
            _set("evaluate", "Evaluating yesterday's forecasts", 0.3)
            result["evaluated"] = evaluate_matured(db)
            drift = drift_check(db)
            result["drift"] = drift
            ages = [(utcnow().date() - (r.train_end or date.min)).days for r in production_models(db).values()]
            stale = any(a > MAX_MODEL_AGE_DAYS for a in ages)
            drifted = any(v["drifted"] for v in drift.values()) and min(ages, default=0) >= RETRAIN_COOLDOWN_DAYS
            if drifted or stale or not ages:
                _set("training", "Drift or staleness detected — retraining", 0.4)
                result["retrained"] = run_training(db, reason="drift" if not stale else "staleness")["version"]
            _set("inference", "Refreshing features and forecasts", 0.9)
            result["inference"] = run_inference(db)
            result["cache_keys_cleared"] = cache.invalidate("assay:")
            run.status, run.finished_at, run.detail_json = "success", utcnow(), result
            db.commit()
        _set("ready", "Daily pipeline finished", 1.0)
    except Exception as exc:  # noqa: BLE001
        log.exception("daily pipeline failed")
        STATE.update(stage="error", message=str(exc), last_error=str(exc))
        _close_open_runs("failed", str(exc))
        result["error"] = str(exc)
    finally:
        STATE["running"] = False
        _lock.release()
    return result
