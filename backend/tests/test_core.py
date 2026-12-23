"""Core guarantees: no look-ahead in features, correct targets, sane conversion, working API."""
from __future__ import annotations

import os

os.environ.setdefault("DATA_SOURCE", "synthetic")

import numpy as np
import pandas as pd
import pytest

from app.data import synthetic
from app.ml.features import build_dataset, build_features, target_index
from app.services import conversion


def _frame() -> pd.DataFrame:
    frames = synthetic.generate(years=4)
    df = frames["XAUUSD"].copy()
    df["dxy"] = frames["DXY"]["close"]
    df["xag"] = frames["XAGUSD"]["close"]
    return df


def test_features_have_no_lookahead():
    """Changing future prices must not change any feature computed before them."""
    df = _frame()
    cut = len(df) - 60
    f1 = build_features(df).iloc[:cut]
    shocked = df.copy()
    shocked.iloc[cut:, shocked.columns.get_loc("close")] *= 1.5
    shocked.iloc[cut:, shocked.columns.get_loc("dxy")] *= 0.7
    f2 = build_features(shocked).iloc[:cut]
    pd.testing.assert_frame_equal(f1, f2)


def test_target_is_forward_return():
    df = _frame()
    X, y, pos = build_dataset(df, 7)
    d = X.index[100]
    expected = np.log(df["close"].iloc[int(pos.loc[d])] / df.loc[d, "close"])
    assert y.loc[d] == pytest.approx(expected)
    assert df.index[int(pos.loc[d])] >= d + pd.Timedelta(days=7)
    assert y.iloc[-3:].isna().all()  # unknown future targets are NaN, never filled


def test_target_index_calendar_semantics():
    idx = pd.bdate_range("2025-01-06", periods=10, tz="UTC")  # Mon..Fri, Mon..Fri
    pos = target_index(idx, 1)
    assert idx[pos[4]].day_name() == "Monday"  # Friday + 1 day -> next session


def test_inr_conversion():
    v = conversion.inr_per_10g(3110.34768, 90.0, "24K", duty_pct=0, gst_pct=0, premium_pct=0)
    assert v == pytest.approx(100 * 10 * 90 * 0.999, rel=1e-9)
    assert conversion.inr_per_10g(3000, 85, "22K") < conversion.inr_per_10g(3000, 85, "24K")


def test_backfill_quality(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import models  # noqa: F401
    from app.data import ingest
    from app.db import Base

    engine = create_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as db:
        detail = ingest.backfill(db, "synthetic")
        assert detail["source"] == "synthetic"
        assert detail["quality"]["ok"] and detail["quality"]["non_positive"] == 0
        before = detail["quality"]["rows"]
        ingest.backfill(db, "synthetic")  # idempotent upserts: no duplicate rows
        assert ingest.quality_report(db)["rows"] == before
