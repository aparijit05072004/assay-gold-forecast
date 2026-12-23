"""Operational endpoints: health, freshness, pipeline control, WebSocket ticker."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..cache import cache
from ..config import get_settings
from ..db import get_db
from ..data.ingest import current_source, quality_report
from ..models import MarketPrice, PipelineRun, Prediction, PredictionEval, PriceAlert, User
from ..pipeline import daily as pipeline
from ..schemas import iso
from ..security import require_admin, user_id_from_token
from ..services.broadcaster import broadcaster
from ..services.ticker import ticker

router = APIRouter(tags=["system"])
ws_router = APIRouter()


@router.get("/system/status")
def status(db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    last_bar = db.scalar(select(func.max(MarketPrice.time)).where(
        MarketPrice.symbol == "XAUUSD", MarketPrice.interval == "1d"))
    runs = db.scalars(select(PipelineRun).order_by(PipelineRun.id.desc()).limit(12)).all()
    tick_age = (datetime.now(timezone.utc) - ticker.last_tick_at).total_seconds() if ticker.last_tick_at else None
    return {
        "pipeline": pipeline.STATE,
        "data_source": current_source(db),
        "live_mode": ticker.mode,
        "alerts_active": ticker.trusted,
        "cache_backend": cache.kind,
        "database": db.get_bind().dialect.name,
        "ws_clients": broadcaster.clients,
        "freshness": {
            "last_daily_bar": iso(last_bar),
            "last_tick_at": iso(ticker.last_tick_at),
            "tick_age_seconds": tick_age,
            "tick_stale": tick_age is None or tick_age > max(30, s.poll_seconds * 3 if ticker.mode == "yfinance" else 30),
        },
        "quality": quality_report(db),
        "counts": {
            "daily_bars": db.scalar(select(func.count()).select_from(MarketPrice).where(MarketPrice.interval == "1d")),
            "predictions": db.scalar(select(func.count()).select_from(Prediction)),
            "evaluations": db.scalar(select(func.count()).select_from(PredictionEval)),
            "users": db.scalar(select(func.count()).select_from(User)),
            "active_alerts": db.scalar(select(func.count()).select_from(PriceAlert).where(PriceAlert.status == "ACTIVE")),
        },
        "drift": pipeline.drift_check(db),
        "schedule": {"daily_pipeline_utc_hour": s.pipeline_hour_utc, "horizons": s.horizons},
        "runs": [{"id": r.id, "kind": r.kind, "status": r.status, "started_at": iso(r.started_at),
                  "finished_at": iso(r.finished_at), "detail": r.detail_json} for r in runs],
    }


@router.post("/system/pipeline/run", dependencies=[Depends(require_admin)], status_code=202)
async def run_pipeline(mode: str = Query("daily", pattern="^(daily|retrain)$")) -> dict:
    if pipeline.STATE.get("running"):
        return {"accepted": False, "message": "A pipeline run is already in progress."}
    live = dict(ticker.prices)

    def job() -> None:
        if mode == "retrain":
            pipeline.bootstrap(True)
        else:
            pipeline.daily(live)
        ticker.load_reference()  # pick up new closes, and a new source if history was replaced

    asyncio.get_running_loop().run_in_executor(None, job)
    return {"accepted": True, "mode": mode}


@ws_router.websocket("/ws/spot-ticker")
async def spot_ticker(ws: WebSocket) -> None:
    """Public price stream. Send {"type": "auth", "token": "<jwt>"} to also receive your own alerts.

    The token travels in a message, not the URL, so it stays out of access logs.
    """
    await ws.accept()
    sub = broadcaster.subscribe()

    async def send() -> None:
        while True:
            await ws.send_text(await sub.queue.get())

    async def receive() -> None:
        while True:
            try:
                msg = json.loads(await ws.receive_text())
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("type") == "auth":
                sub.user_id = user_id_from_token(str(msg.get("token") or ""))

    tasks: list[asyncio.Task] = []
    try:
        if snap := ticker.snapshot():
            await ws.send_json(snap)
        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            t.result()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        broadcaster.unsubscribe(sub)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
