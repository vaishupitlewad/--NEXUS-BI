# NEXUS BI

NEXUS BI is a React and FastAPI business intelligence workspace. Users can upload CSV/Excel files, inspect dataset summaries, ask questions grounded in uploaded data when OpenAI is configured, forecast numeric trends, and export PDF/CSV reports.

## Architecture

- `frontend/`: React 19, TypeScript, Vite, Recharts and Lucide.
- `backend/main.py`: FastAPI routes, validation, analytics, authentication and report generation.
- SQLAlchemy supports `DATABASE_URL`; SQLite is the local default and PostgreSQL URLs use psycopg.
- Uploaded dataset bytes are persisted in the database. The existing per-user upload path remains as a fallback for datasets created before database persistence.

## Features

- Registration, login and logout with PBKDF2 password hashes and signed, expiring JWT bearer tokens.
- Per-user dataset access, CSV and Excel parsing, statistical summaries, correlations, IQR anomaly counts and dataset preview.
- Dataset filtering, sorting, row paging, missing-value/duplicate cleaning, dataset deletion and processed CSV download.
- Date-aware linear regression trend forecasts with approximate residual intervals and stated limitations.
- OpenAI Responses API advisor. If `OPENAI_API_KEY` is missing or the service fails, the API returns an error instead of presenting local output as AI.
- PDF reports with executive summaries, dataset metrics, an observed-data chart and the latest saved AI recommendation when available. Report and user activity history is persistent and user-scoped.
- Request throttling on registration, login, uploads and AI questions. The current limiter is process-local; use a shared limiter before running multiple backend instances.
- Responsive dashboard, saved dark/light theme, and interactive chart tooltips.

## Local setup

### Backend

From `backend/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "sqlite:///./nexus_bi.db"
$env:JWT_SECRET = "set-a-long-random-development-secret"
$env:FRONTEND_URLS = "http://localhost:5173"
uvicorn main:app --reload
```

For PostgreSQL, set `DATABASE_URL` to the provider connection string. The app normalizes `postgres://` and `postgresql://` to psycopg. Do not commit secrets or production credentials.

### Frontend

From `frontend/`:

```powershell
npm ci
Copy-Item .env.example .env.local
# Set VITE_API_URL in .env.local to the running backend origin.
npm run dev
```

## Environment variables

| Variable | Location | Purpose |
|---|---|---|
| `DATABASE_URL` | Backend environment | SQLAlchemy database connection. SQLite is the local default; use managed PostgreSQL in production. |
| `JWT_SECRET` | Backend environment | Signs auth tokens. Required when `ENVIRONMENT=production`. |
| `ENVIRONMENT` | Backend environment | Set to `production` on Render. |
| `FRONTEND_URLS` | Backend environment | Comma-separated exact frontend origins allowed by CORS. |
| `OPENAI_API_KEY` | Backend environment | Enables the real AI Advisor; never expose it to Vite. |
| `OPENAI_MODEL` | Backend environment | Optional OpenAI model override. |
| `VITE_API_URL` | Frontend build environment | Render API origin used by the built frontend; no trailing slash. |

## Deployment

### Netlify

The repository root `netlify.toml` sets `frontend` as the base, builds with `npm run build`, publishes `dist`, and configures SPA fallback routing. Set `VITE_API_URL` in **Netlify >  Site configuration >  Environment variables** before building the frontend.

### Render

`render.yaml` defines the FastAPI web service, health check and required environment-variable slots. Set `DATABASE_URL`, `JWT_SECRET`, `OPENAI_API_KEY`, and `FRONTEND_URLS` in **Render >  backend service >  Environment**. Use the actual provider URLs; this repository intentionally contains no deployment domains or credentials.

Production startup runs `alembic upgrade head`; the initial migration creates SQLAlchemy metadata tables while preserving existing data on downgrade. Configure a managed PostgreSQL `DATABASE_URL` in Render before production use.

## Tests

From `backend/`:

```powershell
python -m unittest discover -s tests -v
python -m py_compile main.py tests/test_api.py
```

From `frontend/`:

```powershell
npm run build
npm run lint
```

The automated suite uses temporary SQLite databases and checks auth, upload, isolation, analytics, forecasting, cleaning, report/history persistence, API throttling and the unconfigured OpenAI error path. A live PostgreSQL connection and successful OpenAI request still require deployment credentials and have not been verified in this repository.

## Screenshots

Add dashboard and analytics screenshots here after capturing the deployed or local application.
