"""Central configuration, loaded from environment variables / backend/.env."""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
ARTIFACT_DIR = BACKEND_DIR / "artifacts"

# Values that have been published in this repository, so they protect nothing.
PUBLIC_SECRETS = {"", "change-me-in-production-please-32+chars", "dev-admin-token"}
MIN_SECRET_LENGTH = 32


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
    #                and switch to real data on a later start once it is reachable
    # "yfinance"  -> real data only (startup fails loudly if unavailable)
    # "synthetic" -> deterministic synthetic market (no network needed)
    data_source: str = "auto"
    history_years: int = Field(default=12, ge=6, le=40)
    # "auto"      -> poll real quotes when the history is real, simulate otherwise
    # "simulated" -> micro-ticks around the last close (never stored or alerted on
    #                when the history is real)
    # "yfinance"  -> always poll Yahoo Finance for the latest futures quote
    live_mode: str = "auto"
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
    calibration_days: int = 500     # earlier out-of-sample rows used only to calibrate
    drift_ratio: float = 1.5        # rolling 30d MAPE vs backtest MAPE that triggers a retrain
    pipeline_hour_utc: int = 22     # daily run after COMEX settlement

    # --- Security ----------------------------------------------------------
    # Leave empty in development: a random secret is created in backend/data.
    # Any other ENVIRONMENT refuses to start without real values.
    jwt_secret: str = ""
    jwt_expiry_minutes: int = 60 * 24 * 7
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    admin_token: str = ""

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
    s = Settings()
    _check_secrets(s)
    return s


def _check_secrets(s: Settings) -> None:
    weak = [name for name in ("jwt_secret", "admin_token")
            if getattr(s, name) in PUBLIC_SECRETS or len(getattr(s, name)) < MIN_SECRET_LENGTH]
    if not weak:
        return
    if s.environment != "development":
        raise RuntimeError(
            f"Refusing to start with ENVIRONMENT={s.environment}: set {' and '.join(w.upper() for w in weak)} "
            f"to private random values of at least {MIN_SECRET_LENGTH} characters "
            '(python -c "import secrets; print(secrets.token_urlsafe(48))").'
        )
    for name in weak:
        setattr(s, name, _local_secret(name))


def _local_secret(name: str) -> str:
    """Random per-machine development secret, kept so restarts don't sign everyone out."""
    path = DATA_DIR / f".{name}"
    try:
        with path.open("x") as f:
            f.write(secrets.token_urlsafe(48))
        path.chmod(0o600)
    except FileExistsError:
        pass
    return path.read_text().strip()
