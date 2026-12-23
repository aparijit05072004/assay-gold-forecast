"""Optional Prefect deployment of the daily pipeline.

    pip install prefect
    python -m app.pipeline.flows          # run once
    prefect deploy ...                    # or schedule it in Prefect Cloud/Server

The API already runs the same pipeline on an in-process schedule, so Prefect
is only needed when you want orchestration outside the web process.
"""
from __future__ import annotations

from prefect import flow, task  # type: ignore

from ..db import init_db
from . import daily


@task(retries=2, retry_delay_seconds=300)
def run_daily() -> dict:
    return daily.daily()


@flow(name="assay-daily-forecast")
def daily_flow() -> dict:
    init_db()
    return run_daily()


if __name__ == "__main__":
    daily_flow()
