# Bahn Delay Tracker

Finds the **most reliable** train connection between German stations, based on real delays
recorded from Deutsche Bahn, and shows how punctual stations and lines really are.

It started in 2021 as a Django route finder that searched hand-entered cities and trains with a
depth-first search. That idea now runs on real data: a collector records every arrival and
departure at a set of stations, and the search ranks connections by how late they usually are,
not just by the timetable. (The original Django app is in the git history.)

## Features

- **Reliable connection search.** Direct trains and connections with one change, ranked by
  expected arrival including typical delay. Each option shows its on-time chance and, for
  changes, how often the first train arrived too late to make it. Optional required stop and
  maximum travel time.
- **Delay statistics.** Per station, line and hour of day: average delay, on-time share
  (under 6 minutes, DB's own definition) and cancellations.
- **Continuous collection.** Planned timetables hourly, changes every 3 minutes, retries with
  backoff, raw responses archived so data can be re-parsed.
- **Dashboard.** React + TypeScript single-page app on top of the API.

## Architecture

```
DB Timetables API ──> collector (APScheduler) ──> PostgreSQL ──> FastAPI ──> React dashboard
                           └── raw XML archive (gzip)
```

| Part | Path | Stack |
|---|---|---|
| Collector | `tracker/collector/` | Python 3.12, httpx, APScheduler, defusedxml |
| Database | `tracker/db/` | PostgreSQL, SQLAlchemy 2, Alembic |
| Stats + search API | `tracker/api/`, `tracker/routing/` | FastAPI, Pydantic |
| Dashboard | `dashboard/` | React 19, TypeScript, Vite, Recharts |
| Ops | `docker-compose.yml`, `.github/workflows/` | Docker, GitHub Actions |

## Run locally

Needs Docker (Docker Desktop or [Colima](https://github.com/abiosoft/colima)), Python 3.12 and
Node 24, plus a free API key from [developers.deutschebahn.com](https://developers.deutschebahn.com/)
with the Timetables API subscribed.

```bash
cp .env.example .env        # fill in DB_CLIENT_ID, DB_API_KEY and POSTGRES_PASSWORD
mkdir -p data               # raw archive; on Linux make it writable for uid 1000
docker compose up -d        # PostgreSQL, migrations, collector, API on :8000
cd dashboard && npm ci && npm run dev    # dashboard on :5173
```

API docs: http://localhost:8000/docs

## Development

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest --cov                              # offline, no API key needed
.venv/bin/python -m tracker.cli stations "Heilbronn Hbf"
.venv/bin/python -m tracker.cli delays --eva 8000157
.venv/bin/python -m tracker.api.openapi_export > dashboard/openapi.json
cd dashboard && npm run gen:api && npm test && npm run build
```

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DB_CLIENT_ID`, `DB_API_KEY` | DB API Marketplace credentials (collector only) | none |
| `DATABASE_URL` | SQLAlchemy URL | `sqlite:///tracker.db` |
| `RAW_ARCHIVE_DIR` | Folder for gzip raw API responses | `data/raw` |
| `CORS_ORIGINS` | Browser origins allowed to call the API, comma-separated | `http://localhost:5173` |
| `VITE_API_URL` | API base URL for the dashboard | `http://localhost:8000` |

## Data source and license

Timetable and delay data comes from the [Deutsche Bahn Timetables API](https://developers.deutschebahn.com/)
(© Deutsche Bahn / DB InfraGO AG), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- `tracker/tests/fixtures/recorded/` holds API responses saved unchanged.
- Delay figures shown by the tracker are derived from that data (merged, aggregated).
  Deutsche Bahn does not endorse this project.
