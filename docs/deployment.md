# Deployment

[Back to the project](../README.md)

## Docker

```bash
npm run docker:env
docker compose up --build
```

The first command writes `.env` with random secrets and never overwrites an existing file. Keep that file private.
The second starts TimescaleDB, Redis, the API and the website at <http://localhost:3000>.

Every port is bound to your own machine. To publish the site:

1. Put a reverse proxy with HTTPS in front of ports 3000 and 8000. It must pass WebSocket connections.
2. Set `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_WS_URL` (starting with `wss://`) and `CORS_ORIGINS` in
   `docker-compose.yml` to your public addresses, then rebuild.
3. Set `FORWARDED_ALLOW_IPS` on the `api` service to the proxy's address. Without it, all visitors share one
   rate limit.

Run a single API process. The ticker, scheduler and WebSocket connections live inside it.

> **Upgrading an older copy?** The database password used to be fixed as `assay`, and an existing `pgdata` volume
> keeps it. Set `POSTGRES_PASSWORD=assay` in `.env` to connect, then change the password in PostgreSQL and `.env`.

## Security

| Setting | Behaviour |
|---|---|
| `ENVIRONMENT` | With anything but `development`, the API refuses to start unless both secrets are private and at least 32 characters long |
| `JWT_SECRET` | Signs sign-in tokens. Changing it signs everyone out |
| `ADMIN_TOKEN` | Needed to start pipeline runs from the System page or with the `X-Admin-Token` header |

If you ran an older version anywhere public, change `JWT_SECRET` and `ADMIN_TOKEN` there: the old defaults were
published in this repository.

## Local development against PostgreSQL and Redis

```bash
docker compose up -d db redis
backend/.venv/bin/pip install -r backend/requirements-optional.txt
```

Then set these in `backend/.env`, using the password from `.env`:

```
DATABASE_URL=postgresql+psycopg://assay:<password>@localhost:5432/assay
REDIS_URL=redis://localhost:6379/0
```

`backend/sql/continuous_aggregates.sql` adds an optional weekly price aggregate.

## Optional services

Set these in `backend/.env`:

- `RESEND_API_KEY`: sends triggered alerts by e-mail
- `SENTRY_DSN`: error tracking
- `MLFLOW_TRACKING_URI`: logs training runs. They are always saved as JSON in `backend/artifacts/runs/`
- Prefect: `python -m app.pipeline.flows` runs the daily job as a flow

## The demo site

GitHub Pages hosts files only, so it can't run the Python server. `npm run demo:build` runs the real pipeline on
the synthetic market, saves its API responses as JSON and exports the website around them. Ticks are simulated in
the browser, alerts stay in that browser, and there are no accounts.

`.github/workflows/pages.yml` rebuilds and publishes it whenever the backend or website changes on `main`. To refresh
its dates, run the **Demo site** workflow from the Actions tab.
