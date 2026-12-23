"""Central configuration, loaded from environment variables / backend/.env."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
ARTIFACT_DIR = BACKEND_DIR / "artifacts"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    app_name: str = "Assay Gold Forecasting API"
    environment: str = "development"

    # --- Storage -----------------------------------------------------------
    # SQLite works out of the box. Point this at PostgreSQL + TimescaleDB for
    # production, e.g. postgresql+psycopg://assay:assay@localhost:5432/assay
    database_url: str = f"sqlite:///{(DATA_DIR / 'assay.db').as_posix()}"
    # Optional. When unset or unreachable, an in-process TTL cache is used.
    redis_url: str | None = None

    # --- Market data -------------------------------------------------------
    # "auto"      -> try Yahoo Finance / FRED, fall back to synthetic data offline
    # "yfinance"  -> real data only (startup fails loudly if unavailable)
    # "synthetic" -> deterministic synthetic market (no network needed)
    data_source: str = "auto"
    history_years: int = 12
    # "simulated" -> micro-ticks every few seconds around the last close
    # "yfinance"  -> poll Yahoo Finance for the latest futures quote
    live_mode: str = "simulated"
    tick_seconds: float = 3.0
    poll_seconds: float = 60.0

    # --- India localisation (INR per 10g) -----------------------------------
    import_duty_pct: float = 6.0   # basic customs duty + AIDC on gold
    gst_pct: float = 3.0           # GST on gold
    local_premium_pct: float = 0.0  # dealer premium / discount spread

    # --- Forecasting -------------------------------------------------------
    horizons: list[int] = [1, 7, 30]
    backtest_days: int = 260        # out-of-sample walk-forward window
    backtest_step: int = 20         # refit cadence inside the walk-forward
    drift_mape_threshold: float = 4.0  # % rolling 30d MAPE triggering retrain
    pipeline_hour_utc: int = 22     # daily run after COMEX settlement

    # --- Security ----------------------------------------------------------
    jwt_secret: str = "change-me-in-production-please-32+chars"
    jwt_expiry_minutes: int = 60 * 24 * 7
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    admin_token: str = "dev-admin-token"

    # --- Notifications -----------------------------------------------------
    resend_api_key: str | None = None
    email_from: str = "Assay Alerts <alerts@example.com>"

    # --- Observability ------------------------------------------------------
    sentry_dsn: str | None = None
    mlflow_tracking_uri: str | None = None


@lru_cache
def get_settings() -> Settings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    return Settings()
