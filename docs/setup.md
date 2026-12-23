# Setup

[Back to the project](../README.md)

## Requirements

Python 3.10–3.13 and Node.js 20.9 or newer. Docker is optional.

## Commands

| Command | What it does |
|---|---|
| `npm run setup` | Creates `backend/.venv`, installs packages, writes the `.env` files |
| `npm run dev` | Starts the API on port 8000 and the website on port 3000 |
| `npm test` | Runs the backend tests |
| `npm run build` | Type-checks and builds the website |
| `npm run reset` | **Deletes** the local database (accounts and alerts included) and trained models |
| `npm run demo:build` | Builds the static demo into `frontend/out` |

The API reference is at <http://localhost:8000/docs> while the server runs.

### VS Code

- **Run and Debug → Full stack: API + Web** starts both with the Python debugger attached.
- **Terminal → Run Task** has setup, run, test and reset.

### Running each half by hand

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

## Settings

Edit `backend/.env`; every option is described in [`backend/.env.example`](../backend/.env.example).
The two you are most likely to change:

**`DATA_SOURCE`: where price history comes from**

| Value | Behaviour |
|---|---|
| `auto` (default) | Real data from Yahoo Finance and FRED. If they can't be reached, a synthetic market. A later start switches to real data once it is reachable, replacing the synthetic prices, models and forecasts. Accounts and alerts are kept. |
| `yfinance` | Real data only. The pipeline reports an error if it is unavailable. |
| `synthetic` | A repeatable made-up market that needs no network. |

To go from real data to synthetic, change the value and run `npm run reset`.

**`LIVE_MODE`: where the moving price comes from**

| Value | Behaviour |
|---|---|
| `auto` (default) | Real quotes when the history is real, simulated ticks otherwise. |
| `yfinance` | Polls Yahoo Finance every `POLL_SECONDS`. |
| `simulated` | Small random moves around the last close. Over real history they are for display only: alerts pause and nothing is stored. |

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Can't reach the API" | The backend isn't running on port 8000. Check the `[api]` lines in the terminal. |
| `lightgbm` import error on macOS | `brew install libomp`, then run `npm run setup` again. |
| Port 3000 or 8000 is in use | Stop the other program, or change the port in `scripts/dev.mjs` and `frontend/.env.local`. |
| "Not enough price history" | Raise `HISTORY_YEARS` (6 is the minimum, 12 the default). |
| Still on synthetic data | Yahoo Finance may be limiting requests. Restart later. The server log gives the reason. |
| Pipeline buttons ask for a token | You are not connecting from the same machine, or the server isn't in development mode. Enter `ADMIN_TOKEN`. In development it is saved in `backend/data/.admin_token`. |
