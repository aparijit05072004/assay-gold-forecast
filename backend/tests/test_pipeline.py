"""Session clock, data dating, scoring and model blending."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import func, select

from app.data import ingest, sources, synthetic
from app.market_clock import last_settled_session, market_open, session_date
from app.ml import engine as eng
from app.ml.features import load_market_frame
from app.models import MarketPrice, ModelRegistry, PipelineRun, Prediction, PredictionEval, utcnow
from app.pipeline import daily


def utc(*a) -> datetime:
    return datetime(*a, tzinfo=timezone.utc)


@pytest.mark.parametrize("now, settled, is_open", [
    (utc(2026, 12, 23, 7, 45), date(2026, 12, 22), True),    # Wednesday morning: today has not closed
    (utc(2026, 12, 23, 22, 5), date(2026, 12, 23), False),   # winter close is 22:00 UTC
    (utc(2026, 7, 8, 20, 59), date(2026, 7, 7), True),
    (utc(2026, 7, 8, 21, 5), date(2026, 7, 8), False),       # summer close is 21:00 UTC
    (utc(2026, 12, 26, 12, 0), date(2026, 12, 25), False),   # Saturday
])
def test_session_clock(now, settled, is_open):
    assert last_settled_session(now) == settled
    assert market_open(now) is is_open


def test_sunday_evening_belongs_to_monday():
    assert session_date(utc(2026, 12, 27, 23, 30)) == date(2026, 12, 28)


def test_daily_bars_keep_their_exchange_date_in_summer():
    idx = pd.DatetimeIndex(["2026-07-07", "2026-12-08"]).tz_localize("Europe/London")
    assert [d.date() for d in sources._utc_index(idx, daily=True)] == [date(2026, 7, 7), date(2026, 12, 8)]


def bars(closes, days):
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=days)


def test_unfinished_session_is_not_stored(db, monkeypatch):
    today = pd.Timestamp(last_settled_session(), tz="UTC") + pd.offsets.BDay(1)
    days = pd.bdate_range(end=today, periods=5)
    assert len(ingest.settled(bars([1, 2, 3, 4, 5], days))) == 4


def test_cpi_yoy_skips_an_unpublished_month():
    months = [date(y, m, 1) for y in (2024, 2025, 2026) for m in range(1, 13)]
    index = {d: 300 * 1.03 ** (i / 12) for i, d in enumerate(months)}
    del index[date(2025, 10, 1)]
    yoy = ingest.cpi_yoy(index)
    assert date(2026, 10, 1) not in yoy
    assert all(v == pytest.approx(3.0) for v in yoy.values())


def seed_prediction(db, target: date) -> Prediction:
    reg = ModelRegistry(model_name="m", version="v", horizon_days=1, artifact_uri="x")
    db.add(reg)
    db.flush()
    p = Prediction(model_id=reg.id, generated_at=utcnow(), as_of_date=target - timedelta(days=1), target_date=target,
                   horizon_days=1, base_price=4000, p10_price=3980, p50_price=4005, p90_price=4030)
    db.add(p)
    db.commit()
    return p


def test_forecast_waits_for_its_target_to_settle(db):
    days = pd.bdate_range(end=pd.Timestamp(last_settled_session(), tz="UTC"), periods=30)
    ingest.upsert_bars(db, "XAUUSD", "1d", bars([4000.0] * 30, days))
    pending = (days[-1] + pd.offsets.BDay(1)).date()
    seed_prediction(db, pending)
    assert daily.evaluate_matured(db) == 0
    ingest.upsert_bars(db, "XAUUSD", "1d", bars([3900.0], pd.DatetimeIndex([pd.Timestamp(pending, tz="UTC")])))
    db.commit()
    assert daily.evaluate_matured(db) == 1
    e = db.scalars(select(PredictionEval)).one()
    assert e.actual_close == 3900 and not e.direction_correct and not e.within_band


def test_failed_run_is_recorded_as_failed(db, monkeypatch):
    def boom(_):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(daily, "evaluate_matured", boom)
    assert daily.daily()["error"] == "simulated failure"
    run = db.scalars(select(PipelineRun)).one()
    assert run.status == "failed" and run.finished_at and "simulated" in run.detail_json["reason"]


def test_real_data_replaces_the_synthetic_fallback(db, monkeypatch):
    monkeypatch.setattr(ingest.get_settings(), "data_source", "auto")
    db.add(PipelineRun(kind="backfill", status="success", detail_json={"source": "synthetic"}))
    seed_prediction(db, date(2026, 1, 5))

    def offline(*a, **k):
        raise RuntimeError("offline")
    monkeypatch.setattr(sources, "yahoo_history", offline)
    assert ingest.upgrade_to_real(db) is False
    assert db.scalar(select(func.count()).select_from(Prediction)) == 1
    monkeypatch.setattr(sources, "yahoo_history", lambda *a, **k: None)
    assert ingest.upgrade_to_real(db) is True
    assert db.scalar(select(func.count()).select_from(Prediction)) == 0


def test_model_gets_no_weight_unless_it_beats_the_baseline():
    assert eng.blend_weight(np.array([1.2]), np.array([1.0])) == 0.0
    assert eng.blend_weight(np.array([1.0]), np.array([3.0])) == pytest.approx(0.75)


def test_margin_widens_when_outcomes_overlap():
    rng = np.random.default_rng(0)
    y, q = rng.normal(0, 1, 300), np.tile([-1.0, 0.0, 1.0], (300, 1))
    assert eng.conformal_margin(q, q, y, 0.5, 30) > eng.conformal_margin(q, q, y, 0.5, 1)


def test_short_history_gives_a_clear_error():
    df = synthetic.generate(years=3)["XAUUSD"]
    with pytest.raises(RuntimeError, match="HISTORY_YEARS"):
        eng.walk_forward(df, 7, 260, 20, 500)


def test_train_forecast_and_retrain_end_to_end(db, monkeypatch):
    """One small real run: history, backtest, forecast; then a retrain must not rewrite the forecast."""
    s = ingest.get_settings()
    for k, v in {"history_years": 6, "horizons": [7], "backtest_days": 60, "calibration_days": 80, "backtest_step": 30}.items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(eng, "NUM_BOOST_ROUND", 20)
    daily.bootstrap()
    assert daily.STATE["stage"] == "ready", daily.STATE
    live = db.scalars(select(Prediction).where(Prediction.is_backfill.is_(False))).one()
    assert live.as_of_date == last_settled_session()
    assert live.p10_price < live.p50_price < live.p90_price
    before = (live.id, live.p50_price, live.model_id, live.generated_at)
    daily.bootstrap(force_train=True)
    db.expire_all()
    live = db.scalars(select(Prediction).where(Prediction.is_backfill.is_(False))).one()
    assert (live.id, live.p50_price, live.model_id, live.generated_at) == before
    assert load_market_frame(db).index.max().date() == last_settled_session()
    assert db.scalar(select(func.count()).select_from(MarketPrice)) > 0
