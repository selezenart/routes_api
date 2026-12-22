# Bahn Delay Tracker

[![CI](https://github.com/selezenart/routes_api/actions/workflows/ci.yml/badge.svg)](https://github.com/selezenart/routes_api/actions/workflows/ci.yml)
[![Collect](https://github.com/selezenart/routes_api/actions/workflows/collect.yml/badge.svg)](https://github.com/selezenart/routes_api/actions/workflows/collect.yml)

Finds the **most reliable** train connection between German stations, based on real delays
recorded from Deutsche Bahn, and shows how punctual stations and lines really are.

**Live demo:** [bahn-delay-tracker.vercel.app](https://bahn-delay-tracker.vercel.app) ·
API docs: [bahn-delay-tracker-api.vercel.app/docs](https://bahn-delay-tracker-api.vercel.app/docs)

It started in 2021 as a Django route finder that searched hand-entered cities and trains with a
depth-first search. That idea now runs on real data: a collector records every arrival and
departure at 100 stations (91 in Germany, plus Paris, Prague, Amsterdam, Basel, Salzburg, Vienna,
Zurich, Luxembourg and Strasbourg for cross-border trains), and the search ranks connections by how late they usually are, not just by
the timetable. (The original Django app is in the git history.)

![Connection search: options ranked by expected arrival, with on-time chance and transfer risk](docs/screenshots/search.jpg)

## Features

- **Reliable connection search.** Direct trains and connections with one change, ranked by
  expected arrival including typical delay. Each option shows its on-time chance and, for
  changes, how often the first train arrived too late to make it. Optional required stop and
  maximum travel time. Searches can be saved in the browser.
- **Delay statistics.** Per station, line and hour of day: average delay, on-time share
  (under 6 minutes, DB's own definition) and cancellations. Only stops the collector actually
  saw at or after their planned time count, so gaps in collection never look punctual.
- **Stations abroad.** Only the trains Deutsche Bahn reports are known there, mostly
  cross-border long-distance services, so they work for international connections from Germany.
- **Continuous collection.** Planned timetables and the change feed for every station, retries
  with backoff, one failing station never stops the others.
- **Dashboard.** React + TypeScript single-page app on top of the API, with API types generated
  from the OpenAPI spec.

| Station page | All stations |
|---|---|
| ![Delay by hour of day at Frankfurt (Main) Hbf](docs/screenshots/station.jpg) | ![Stations ranked by average delay](docs/screenshots/stations.jpg) |

## How it works

```mermaid
flowchart LR
    DB["DB Timetables API<br/>(XML)"] -->|"plan + changes<br/>every 30 min"| C["Collector<br/>Vercel Schedule"]
    C -->|"merge, upsert"| PG[("PostgreSQL<br/>Neon")]
    PG --> API["FastAPI<br/>stats + /connections<br/>Vercel"]
    API -->|"JSON (OpenAPI)"| UI["React dashboard<br/>Vercel"]
```

1. **Collect.** For each station the collector fetches the planned timetable around now and the
   full change feed, merges them into one row per train stop (planned and latest time,
   platform, cancellation) and upserts it into PostgreSQL.
2. **Aggregate.** Delay, Berlin hour and weekday are precomputed per stop, so stats are plain
   SQL `GROUP BY`s that give the same result on SQLite (tests) and PostgreSQL.
3. **Search.** Trains are linked across stations by DB's trip id. Every observed run of a line
   between two stations at the same planned time becomes a "service" with its own delay
   history. A depth-first search over the station graph finds direct and one-change options;
   each is scored by expected arrival delay, including the chance of missing the change and the
   wait for the next train.

| Part | Path | Stack |
|---|---|---|
| Collector | `tracker/collector/` | Python 3.12, httpx, APScheduler, defusedxml |
| Database | `tracker/db/` | PostgreSQL, SQLAlchemy 2, Alembic |
| Stats + search API | `tracker/api/`, `tracker/routing/` | FastAPI, Pydantic |
| Dashboard | `dashboard/` | React 19, TypeScript, Vite, Recharts |
| Ops | `.github/workflows/`, `vercel.json`, `docker-compose.yml` | GitHub Actions, Vercel, Docker |

## Deployment

Runs without a server, on free tiers:

| Part | Where | Notes |
|---|---|---|
| Dashboard | Vercel project from `dashboard/` | `VITE_API_URL` points at the API |
| API | Vercel project from the repo root (`app.py`, region `fra1`) | `DATABASE_URL`, `CORS_ORIGINS` |
| Database | Neon Postgres (Vercel Marketplace) | migrations with `alembic upgrade head` |
| Collector | Vercel Schedule in [`vercel.json`](vercel.json), every 30 minutes | `CRON_SECRET`, `DB_CLIENT_ID`, `DB_API_KEY`; [`collect.yml`](.github/workflows/collect.yml) (GitHub Actions) is a manual backup |

The change feed looks two hours back, so a late run still catches up. Neon's free plan allows
5 GB of transfer a month, so collection reads as little as it can: about 120 MB a day at 100
stations, measured with [`_tools/measure_transfer.py`](_tools/measure_transfer.py) on synthetic data.

For a fully self-hosted setup, `docker compose up -d` runs the whole stack
(PostgreSQL, migrations, collector, API) on any machine.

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

Tests never call the real API: they run on hand-written and recorded XML responses. CI checks
Python tests with an 80% coverage gate, the dashboard tests and build, and that the OpenAPI spec
and the generated TypeScript types are up to date.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DB_CLIENT_ID`, `DB_API_KEY` | DB API Marketplace credentials (collector only) | none |
| `DATABASE_URL` | SQLAlchemy URL; `postgres://` URLs from Neon or Supabase work as is | `sqlite:///tracker.db` |
| `RAW_ARCHIVE_DIR` | Folder for gzip raw API responses, `off` to disable | `data/raw` |
| `CORS_ORIGINS` | Browser origins allowed to call the API, comma-separated | `http://localhost:5173` |
| `POSTGRES_PASSWORD` | Password of the local Docker database (compose only) | none, required |
| `VITE_API_URL` | API base URL for the dashboard | `http://localhost:8000` |

## Data source and license

Timetable and delay data comes from the [Deutsche Bahn Timetables API](https://developers.deutschebahn.com/)
(© Deutsche Bahn / DB InfraGO AG), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- `tracker/tests/fixtures/recorded/` holds API responses saved unchanged.
- Delay figures shown by the tracker are derived from that data (merged, aggregated).
  Deutsche Bahn does not endorse this project.
