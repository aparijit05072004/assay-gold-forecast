# Architecture

[Back to the project](../README.md)

## Components

| Part | Code | Role |
|---|---|---|
| Session clock | `backend/app/market_clock.py` | Decides, in New York time, when a trading day has closed |
| Ingestion | `backend/app/data/` | Yahoo Finance and FRED connectors, synthetic market, quality checks, repeatable loads |
| Models | `backend/app/ml/` | Features, quantile models, backtest, calibration, drivers |
| Pipeline | `backend/app/pipeline/` | First-run bootstrap and the daily job |
| Live ticker | `backend/app/services/ticker.py` | Current price, five-minute and hourly bars, alert checks |
| API | `backend/app/api/` | REST and WebSocket endpoints, accounts, rate limits |
| Website | `frontend/src/` | Pages, charts, theme engine, static demo mode |

## Daily job

It runs on weekdays at 22:05 UTC, after the New York close (17:00 local time).

1. Load new bars. A session still trading is skipped, because its "close" is only the latest price.
2. Score every forecast whose target date has closed.
3. Issue new forecasts. An issued forecast is never changed; a retrained model starts at the next close.
4. Check drift, and retrain if needed ([details](modelling.md#drift-and-retraining)).

A run that fails or is cut off is recorded as `failed` or `interrupted` on the System page.

## Data model

| Table | Contents |
|---|---|
| `market_prices` | Open, high, low, close by symbol, interval and time |
| `macro_indicators` | CPI, Fed funds and 10-year yield, with the date each became public |
| `model_registry` | Model versions, metrics and which one is in production |
| `predictions` | Issued forecasts; rows from the backtest are marked |
| `prediction_evals` | The score of each matured forecast |
| `users`, `price_alerts` | Accounts and alerts |
| `pipeline_runs` | History of backfill, training and daily runs |

SQLite is the default. With PostgreSQL, `market_prices` becomes a TimescaleDB hypertable.
Redis is optional and replaces the in-process cache and rate limiter.

## API

All paths start with `/api/v1`. Full schemas are at `/docs` on a running server.

| Endpoint | Purpose |
|---|---|
| `GET /prices/live` | Latest prices, rupee rates, data source |
| `GET /prices/history` | Bars by symbol and interval |
| `GET /prices/macro` | Macro board |
| `GET /prices/convert` | Unit and purity conversion |
| `GET /predictions/latest` | Current forecasts with drivers |
| `GET /predictions/accuracy` | Track record, optionally by `horizon` |
| `GET /models` | Model versions and metrics |
| `POST /auth/register`, `POST /auth/login` | Accounts |
| `GET`, `PATCH /auth/me` | Profile |
| `GET`, `POST /alerts` · `DELETE /alerts/{id}` · `POST /alerts/{id}/rearm` | Price alerts |
| `GET /system/status` | Freshness, drift, pipeline state |
| `POST /system/pipeline/run` | Start a daily run or retrain (admin) |

`GET /healthz` returns 503 when the last pipeline run failed.

### WebSocket

`/ws/spot-ticker` streams prices to anyone. To receive your own alerts as well, send your token after connecting:

```json
{"type": "auth", "token": "<access token>"}
```

It is sent as a message rather than in the URL so it stays out of access logs.
