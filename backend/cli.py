"""Command-line entrypoints for the data & ML pipeline (Prefect/Airflow-friendly).

Usage (from backend/ with the virtualenv active):
    python cli.py init                 # create tables
    python cli.py backfill [--source synthetic|yfinance|auto]
    python cli.py train                # walk-forward backtest + train + register
    python cli.py infer                # generate latest forecasts
    python cli.py daily                # full daily pipeline
    python cli.py bootstrap            # first-run path (backfill -> train -> infer)
    python cli.py export-demo --out DIR  # JSON snapshot for the static demo site
    python cli.py reset                # delete the local SQLite DB and model artifacts
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


def main() -> None:
    ap = argparse.ArgumentParser(description="Assay data & ML pipeline")
    ap.add_argument("command", choices=["init", "backfill", "train", "infer", "daily", "bootstrap", "export-demo", "reset"])
    ap.add_argument("--source", default=None, help="auto | yfinance | synthetic")
    ap.add_argument("--out", type=Path, default=Path("../frontend/public/demo"), help="export-demo target folder")
    args = ap.parse_args()

    if args.command == "reset":
        from app.config import ARTIFACT_DIR, DATA_DIR

        shutil.rmtree(DATA_DIR, ignore_errors=True)
        shutil.rmtree(ARTIFACT_DIR, ignore_errors=True)
        print("Deleted local database and model artifacts.")
        return

    from app.db import init_db, session_scope

    init_db()
    if args.command == "init":
        print("Tables ready.")
        return
    if args.command == "export-demo":
        from app.demo_export import export

        print("Wrote", ", ".join(export(args.out)))
        return
    from app.data import ingest
    from app.pipeline import daily

    with session_scope() as db:
        if args.command == "backfill":
            out = ingest.backfill(db, args.source)
        elif args.command == "train":
            out = daily.run_training(db, reason="cli")
        elif args.command == "infer":
            out = daily.run_inference(db)
        else:
            out = None
    if args.command == "daily":
        out = daily.daily()
    elif args.command == "bootstrap":
        daily.bootstrap(force_train=True)
        out = daily.STATE
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
