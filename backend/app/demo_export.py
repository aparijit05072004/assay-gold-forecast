"""Write the JSON files behind the static demo, using the real API responses.

    python cli.py export-demo --out ../frontend/public/demo
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from .market_clock import last_settled_session
from .pipeline import daily
from .services.ticker import ticker

FILES = {
    "live": "/prices/live",
    "forecasts": "/predictions/latest",
    "accuracy": "/predictions/accuracy",
    "macro": "/prices/macro",
    "models": "/models",
    "status": "/system/status",
    "history-XAUUSD-1d": "/prices/history?symbol=XAUUSD&interval=1d&limit=5000",
    "history-XAUUSD-1h": "/prices/history?symbol=XAUUSD&interval=1h&limit=1500",
    "history-USDINR-1d": "/prices/history?symbol=USDINR&interval=1d&limit=5000",
}
SPARK_TICKS = 60


def export(out: Path) -> list[str]:
    from .main import app

    daily.bootstrap()
    if daily.STATE["stage"] != "ready":
        raise RuntimeError(f"pipeline did not finish: {daily.STATE['message']}")
    ticker.load_reference()
    if ticker.data_source != "synthetic":
        raise RuntimeError("the public demo must use synthetic data; set DATA_SOURCE=synthetic and a fresh DATABASE_URL")
    for i in range(SPARK_TICKS):
        ticker._simulate()
        ticker.history.append((float(i), ticker.prices["XAUUSD"]))
    ticker.day_high = max(p for _, p in ticker.history)
    ticker.day_low = min(p for _, p in ticker.history)

    out.mkdir(parents=True, exist_ok=True)
    client = TestClient(app)  # not used as a context manager, so background jobs stay off
    for name, path in FILES.items():
        r = client.get(f"/api/v1{path}")
        r.raise_for_status()
        body = r.json()
        if name == "models":  # server file paths mean nothing in a browser
            body["models"] = [{**m, "artifact_uri": ""} for m in body["models"]]
        (out / f"{name}.json").write_text(json.dumps(body, separators=(",", ":")))
    (out / "meta.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(), "last_close": last_settled_session().isoformat()}))
    return sorted(p.name for p in out.glob("*.json"))
