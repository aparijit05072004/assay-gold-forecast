"""Experiment tracking. Uses MLflow when installed + configured, JSON run logs otherwise."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from ..config import ARTIFACT_DIR, get_settings

log = logging.getLogger("assay.tracking")


def log_run(name: str, params: dict, metrics: dict, tags: dict | None = None) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    record = {"name": name, "params": params, "metrics": metrics, "tags": tags or {}, "logged_at": stamp}
    runs = ARTIFACT_DIR / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"{stamp}_{name}.json"
    path.write_text(json.dumps(record, indent=2, default=str))

    uri = get_settings().mlflow_tracking_uri
    if uri:
        try:
            import mlflow  # type: ignore

            mlflow.set_tracking_uri(uri)
            mlflow.set_experiment("assay-gold-forecasting")
            with mlflow.start_run(run_name=name):
                mlflow.log_params({k: v for k, v in params.items() if not isinstance(v, (dict, list))})
                mlflow.log_metrics({k: float(v) for k, v in metrics.items() if isinstance(v, (int, float))})
                mlflow.set_tags(tags or {})
        except Exception as exc:  # noqa: BLE001
            log.warning("MLflow logging skipped: %s", exc)
    return str(path)
