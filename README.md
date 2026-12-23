# Assay — Gold Price Prediction Platform

A full-stack implementation of the *Gold Price Prediction — Website Platform Architecture* blueprint:
live XAU/USD and INR gold rates, 1-day / 7-day / 30-day probabilistic forecasts with confidence
bands, SHAP driver explanations, a public predicted-vs-actual track record, a purity converter and
price alerts. It also has a theme engine with six themes and adjustable transparency.

```
┌──────────────┐   upsert    ┌──────────────────────┐   features   ┌────────────────────────┐
│ Ingestion     │ ──────────▶ │ SQLite / PostgreSQL   │ ───────────▶ │ LightGBM quantiles +    │
│ Yahoo · FRED  │             │ (+ TimescaleDB)       │              │ baseline + CQR + SHAP   │
│ or synthetic  │             │ market_prices, macro, │ ◀─────────── │ walk-forward backtest   │
└──────┬───────┘             │ predictions, evals…   │  predictions └────────────────────────┘
       │ ticks                └──────────┬───────────┘
       ▼                                 │ cached reads (Redis or in-process)
┌──────────────┐  WebSocket   ┌──────────▼───────────┐     REST /api/v1     ┌──────────────────┐
│ Ticker worker │ ───────────▶ │ FastAPI               │ ◀──────────────────▶ │ Next.js dashboard │
│ + alert check │              │ auth · alerts · ops   │                      │ lightweight-charts │
└──────────────┘              └──────────────────────┘                      └──────────────────┘
```

---

## Quick start (VS Code)

**You need:** Python 3.10 – 3.13 and Node.js 20.9+ (LTS). Docker is optional.

1. Unzip the project and open the folder in VS Code (`File → Open Folder…`).
2. Open a terminal (`` Ctrl+` ``) and run:

   ```bash
   npm run setup     # creates backend/.venv, installs Python + Node packages, writes .env files
   npm run dev       # starts the API (port 8000) and the website (port 3000) together
   ```

3. Open **http://localhost:3000**.

On the very first start the backend backfills 12 years of history, runs a walk-forward
backtest and trains 9 models. This takes about a minute; the System page shows progress.
Later starts take a few seconds.

You can also use VS Code itself:

- **Run and Debug → "Full stack: API + Web"** starts both with the Python debugger attached.
- **Terminal → Run Task…** has *Setup*, *Run full stack*, *Backend tests* and *Reset local data and models*.
- Install the recommended extensions when VS Code prompts you.
- On Windows, select the interpreter at `backend\.venv\Scripts\python.exe` (`Ctrl+Shift+P → Python: Select Interpreter`).

### Running the two halves by hand

```bash
# backend
cd backend
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

API docs: **http://localhost:8000/docs**

---

## Real data vs. demo data

`DATA_SOURCE` in `backend/.env` controls where prices come from:

| Value | Behaviour |
|---|---|
| `auto` (default) | Pulls real history from Yahoo Finance (gold, silver, USD/INR, DXY, S&P 500, WTI, US 10Y) and FRED (CPI, Fed funds). If they can't be reached, it falls back to the synthetic market. |
| `yfinance` | Real data only; startup fails loudly if the providers are unreachable. |
| `synthetic` | A deterministic simulated market that needs no network. Use it for offline demos and tests. |

The data source is shown in the ticker tape, on the dashboard and on the System page, so synthetic
numbers can't be mistaken for market prices. To switch sources, change the value and run `npm run reset`,
then `npm run dev`.

`LIVE_MODE=simulated` (default) produces micro-ticks every 3 seconds around the last close, so the live
view moves even on weekends. `LIVE_MODE=yfinance` polls Yahoo Finance every `POLL_SECONDS` instead.
Gold futures (`GC=F`) stand in for spot XAU/USD, because they are the best free proxy available.

---

## Blueprint coverage

| Blueprint section | Where it lives |
|---|---|
| 3.1 Ingestion, idempotent upserts on (symbol, interval, time), exponential backoff, freshness heartbeats | `backend/app/data/ingest.py`, `sources.py` |
| 3.2 Technical, macro and calendar features (incl. Indian festive/wedding windows), **release-time** macro joins | `backend/app/ml/features.py` |
| 3.3 1D/7D/30D targets, LightGBM quantile P10/P50/P90 + statistical baseline ensemble, conformal bands, expanding-window walk-forward with purge gap; RMSE, MAE, MAPE, directional accuracy | `backend/app/ml/engine.py` |
| 3.4 Single ticker worker → pub/sub → WebSocket fan-out; USD/oz → INR/10g for 24K/22K/18K with duty, GST, premium | `backend/app/services/ticker.py`, `conversion.py` |
| 3.5 Fan chart, SHAP drivers, predicted-vs-actual ledger, tick-time price alerts | `frontend/src/app/*`, `backend/app/api/*` |
| 4 Schema: `market_prices`, `macro_indicators`, `model_registry`, `predictions`, `prediction_evals`, `users`, `price_alerts` | `backend/app/models.py` |
| 5 `/api/v1/prices/live` (5 s TTL), `/prices/history`, `/predictions/latest`, `/predictions/accuracy`, `WS /ws/spot-ticker`, `POST /alerts` | `backend/app/api/` |
| 5 Daily pipeline: ingest → evaluate matured → infer → invalidate cache → drift check / retrain | `backend/app/pipeline/daily.py` (scheduled weekdays 22:05 UTC) |
| 7 Disclaimers, central upstream polling, drift + freshness monitoring, sliding-window rate limits, Pydantic validation | throughout; see the System page |

### Honest accuracy

The ensemble is always compared against a random-walk baseline. On real gold data, short-horizon
direction calls typically land in the low-to-mid 50% range, and the baseline is hard to beat. The
Forecast page shows both side by side rather than hiding that. The P10–P90 band is calibrated with
conformalized quantile regression to target 80% coverage, and the Track record page shows the coverage
it actually achieves.

The first training run also writes up to 160 **genuine out-of-sample** walk-forward forecasts per
horizon into the ledger, labelled *Backtest*. That gives the Track record page history from day one.
Forecasts made later by the daily pipeline are labelled *Live*.

---

## Appearance customisation

Click **Appearance** in the header to change:

- **Theme:** Smelt (default), Sapphire Vault, Verdigris, Rose Gold, Ledger (light) and Platinum (light)
- **Accent metal:** presets or any custom colour
- **Buttons:** Solid, Glass or Outline style, with a **button opacity** slider from 0 to 100%
- **Panels:** panel opacity, background blur, corner radius and guilloche engraving intensity
- **Typography:** Engraved (Bodoni Moda + Hanken Grotesk), Ledger (Newsreader + IBM Plex Sans) or Precise (Sora)
- **Density** and **Reduce motion**

Settings are saved in the browser and applied before first paint, so there is no flash of the default
theme. Every colour is a CSS variable (`frontend/src/lib/themes.ts`), so adding a theme means adding
one object to `PRESETS`.

---

## Project layout

```
backend/
  app/
    api/            REST + WebSocket routes (prices, predictions, accounts, system)
    data/           Yahoo/FRED connectors, synthetic market, ingestion + quality checks
    ml/             features, quantile engine + walk-forward + SHAP, experiment tracking
    pipeline/       bootstrap + daily pipeline, optional Prefect flow
    services/       live ticker, alert evaluation, converter, notifications
    models.py       SQLAlchemy schema (blueprint section 4)
  cli.py            python cli.py backfill|train|infer|daily|bootstrap|reset
  tests/            leakage, target, conversion and idempotency tests
frontend/
  src/app/          dashboard, forecast, accuracy, converter, alerts, system, auth pages
  src/components/   charts (fan-band canvas primitive), theme customizer, shell, UI kit
  src/lib/          API client, theme engine, formatting
scripts/            cross-platform setup + dev runners
docker-compose.yml  TimescaleDB + Redis + API + Web
```

---

## Production options

```bash
docker compose up --build          # TimescaleDB + Redis + API + web on :3000 / :8000
# or keep developing locally against real Postgres/Redis:
docker compose up -d db redis
# then in backend/.env:
#   DATABASE_URL=postgresql+psycopg://assay:assay@localhost:5432/assay
#   REDIS_URL=redis://localhost:6379/0
pip install -r backend/requirements-optional.txt
```

With PostgreSQL the API creates the TimescaleDB extension and promotes `market_prices` to a hypertable on
boot. `backend/sql/continuous_aggregates.sql` adds a weekly OHLCV continuous aggregate.

Optional integrations, all configured through `backend/.env`:

- `RESEND_API_KEY`: e-mails triggered alerts
- `SENTRY_DSN`: error tracking
- `MLFLOW_TRACKING_URI`: logs every training run to MLflow. Runs are always written as JSON to `backend/artifacts/runs/`.
- Prefect: `python -m app.pipeline.flows` runs the same daily pipeline as an orchestrated flow.

Before deploying, change `JWT_SECRET` and `ADMIN_TOKEN`, and set `ENVIRONMENT=production`. Outside
development, the System page's pipeline buttons require the `X-Admin-Token` header.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard says "Can't reach the API" | The backend isn't running on port 8000. Check the `[api]` lines in the terminal. |
| `lightgbm` import error on macOS | `brew install libomp`, then re-run `npm run setup`. |
| Port 3000 or 8000 already in use | Stop the other process, or change the port in `scripts/dev.mjs` and `frontend/.env.local`. |
| Want to start over | `npm run reset` deletes the local database and trained models. The next start rebuilds them. |
| Real data never loads | Yahoo Finance sometimes rate-limits. The app falls back to synthetic data; try again later with `npm run reset`. |

---

**Disclaimer:** forecasts are statistical estimates for information and education only, not investment
or financial advice.
