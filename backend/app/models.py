"""ORM models mirroring the blueprint's PostgreSQL + TimescaleDB schema (section 4)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class MarketPrice(Base):
    """OHLCV bars. Hypertable partitioned by `time` on TimescaleDB."""

    __tablename__ = "market_prices"
    # Composite primary key == the blueprint's unique key (symbol, interval, time)
    symbol: Mapped[str] = mapped_column(String(16), primary_key=True)
    interval: Mapped[str] = mapped_column(String(4), primary_key=True)
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0.0)

    __table_args__ = (Index("ix_market_prices_symbol_interval_time", "symbol", "interval", "time"),)


class MacroIndicator(Base):
    __tablename__ = "macro_indicators"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    indicator_code: Mapped[str] = mapped_column(String(16))
    period_date: Mapped[date] = mapped_column(Date)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("indicator_code", "period_date", name="uq_macro_code_period"),
        Index("ix_macro_code_released", "indicator_code", "released_at"),
    )


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    model_name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    horizon_days: Mapped[int] = mapped_column(Integer)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_uri: Mapped[str] = mapped_column(String(512))
    is_production: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    train_end: Mapped[date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (Index("ix_registry_horizon_prod", "horizon_days", "is_production"),)


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("model_registry.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of_date: Mapped[date] = mapped_column(Date)  # last close the forecast was conditioned on
    target_date: Mapped[date] = mapped_column(Date)
    horizon_days: Mapped[int] = mapped_column(Integer)
    base_price: Mapped[float] = mapped_column(Float)
    p10_price: Mapped[float] = mapped_column(Float)
    p50_price: Mapped[float] = mapped_column(Float)
    p90_price: Mapped[float] = mapped_column(Float)
    shap_drivers_json: Mapped[list] = mapped_column(JSON, default=list)
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False)

    evaluation: Mapped[PredictionEval | None] = relationship(back_populates="prediction", uselist=False)

    __table_args__ = (
        Index("ix_predictions_horizon_generated_target", "horizon_days", "generated_at", "target_date"),
        UniqueConstraint("horizon_days", "as_of_date", name="uq_prediction_horizon_asof"),
    )


class PredictionEval(Base):
    __tablename__ = "prediction_evals"
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id"), primary_key=True)
    actual_close: Mapped[float] = mapped_column(Float)
    abs_error: Mapped[float] = mapped_column(Float)
    pct_error: Mapped[float] = mapped_column(Float)
    direction_correct: Mapped[bool] = mapped_column(Boolean)
    within_band: Mapped[bool] = mapped_column(Boolean)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    prediction: Mapped[Prediction] = relationship(back_populates="evaluation")


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    preferred_currency: Mapped[str] = mapped_column(String(3), default="INR")
    preferred_unit: Mapped[str] = mapped_column(String(8), default="10g")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    alerts: Mapped[list[PriceAlert]] = relationship(back_populates="user", cascade="all, delete-orphan")


class PriceAlert(Base):
    __tablename__ = "price_alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    symbol: Mapped[str] = mapped_column(String(16))   # XAUUSD | XAU24K | XAU22K | XAU18K
    unit: Mapped[str] = mapped_column(String(8))      # oz | 10g
    condition: Mapped[str] = mapped_column(String(8))  # ABOVE | BELOW
    target_value: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")  # ACTIVE | TRIGGERED
    note: Mapped[str | None] = mapped_column(String(140), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_price: Mapped[float | None] = mapped_column(Float, nullable=True)

    user: Mapped[User] = relationship(back_populates="alerts")

    __table_args__ = (Index("ix_alerts_status_symbol", "status", "symbol"),)


class PipelineRun(Base):
    """Audit log for ingestion / training / inference runs (data-freshness heartbeats)."""

    __tablename__ = "pipeline_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)
