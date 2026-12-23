"""FastAPI application entrypoint.

Run:  uvicorn app.main:app --reload --port 8000   (from the backend/ folder)
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .api import accounts, predictions, prices, system
from .config import get_settings
from .db import init_db
from .pipeline import daily as pipeline
from .services.ticker import ticker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
log = logging.getLogger("assay")
settings = get_settings()

if settings.sentry_dsn:  # pragma: no cover - optional dependency
    try:
        import sentry_sdk  # type: ignore

        sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.1, environment=settings.environment)
    except ImportError:
        log.warning("SENTRY_DSN set but sentry-sdk is not installed")


async def _scheduler() -> None:
    """Runs the daily pipeline on weekdays at PIPELINE_HOUR_UTC (after COMEX settlement)."""
    while True:
        now = datetime.now(timezone.utc)
        nxt = now.replace(hour=settings.pipeline_hour_utc, minute=5, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        await asyncio.sleep((nxt - now).total_seconds())
        log.info("scheduled daily pipeline starting")
        result = await asyncio.to_thread(pipeline.daily, dict(ticker.prices))
        await asyncio.to_thread(ticker.load_reference)
        log.info("scheduled daily pipeline finished: %s", {k: result.get(k) for k in ("evaluated", "retrained")})


async def _bootstrap_then_tick() -> None:
    await asyncio.to_thread(pipeline.bootstrap)
    await asyncio.to_thread(ticker.load_reference)
    ticker.start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    tasks = [asyncio.create_task(_bootstrap_then_tick()), asyncio.create_task(_scheduler())]
    yield
    for t in tasks:
        t.cancel()
    await ticker.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Live gold spot, multi-horizon quantile forecasts, explainability, accuracy ledger and alerts.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (prices.router, predictions.router, accounts.router, system.router):
    app.include_router(r, prefix="/api/v1")
app.include_router(system.ws_router)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"name": settings.app_name, "docs": "/docs", "status": "/api/v1/system/status"}


@app.get("/healthz", include_in_schema=False)
def healthz(response: Response) -> dict:
    """503 when the last pipeline run failed, so container health checks notice."""
    ok = pipeline.STATE.get("stage") != "error"
    response.status_code = 200 if ok else 503
    return {"ok": ok, "pipeline": pipeline.STATE.get("stage")}
