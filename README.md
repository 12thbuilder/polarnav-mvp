# PolarNav (working title): Antarctic sea-ice monitoring and preliminary route planning

A map-centric decision-support prototype for ships heading to India's Antarctic stations (Maitri, Bharati).
All ice data comes from **NSIDC only**. It is ingested by a daily, idempotent pipeline, kept with full
provenance, and shown with honest freshness labels. Route planning is **preliminary planning assistance,
not navigational instructions**.

> Name: an ice-navigation platform called *PolarNav* already exists (Copernicus Data Space Ecosystem,
> June 2026). Choose a different name before any public launch.

## What works (verified 10 Dec 2026)

| Capability | Status | Data |
|---|---|---|
| Sea-ice concentration map, monthly 2021-01 → 2026-11 (71/71 months) | Working | NSIDC G02202 v6 (final CDR) |
| Sea-ice concentration map, daily, latest 8 Dec 2026 | Working | NSIDC G10016 v4 (NRT CDR) |
| Ice edge (15 % contour) | Working, labelled **Derived** | computed from the displayed grid |
| Daily extent 2021-01-01 → 2026-12-08 + year comparison chart | Working (from the official workbook; the CSV host is blocked here) | NSIDC G02135 v4 |
| Historical playback, year/month controls | Working | as above |
| Daily ingestion: list → compare → download (retry/resume) → validate → store; run history; last-good retained | Working, tested | — |
| Freshness and provenance (observation date, NSIDC publication time, retrieval time, check status) | Working | ingestion metadata |
| Route planner: 3 alternatives, recommendation with reason, hazards, assumptions, via points, confirm | Working | NSIDC grid + validated P134 engine |
| Iceberg observations | **Unavailable**: NSIDC publishes none for current Antarctic waters (see docs/DATA_SOURCES.md) | — |
| Weather (WeatherAPI.com) | Built and tested against documented fields; **needs an API key** | WeatherAPI.com |
| Vessel tracking | **Unavailable**: no verified AIS source | — |

## Run it

```bash
# backend (Python 3.11+)
cd backend
pip install -r requirements.txt
cp .env.example .env                 # optionally add POLARNAV_WEATHERAPI_KEY
python -m polarnav backfill          # first run: 2021-01 → latest (≈75 files, ~1-2 min)
python -m polarnav serve             # http://localhost:8000  (API docs at /docs)

# frontend
cd ../frontend
npm install
npm run dev                          # http://localhost:5173 (proxies /api to :8000)
npm run build                        # production build, then served by the backend at :8000
```

Or with Docker: `cp backend/.env.example backend/.env && docker compose up --build`, then open http://localhost:8000.

### Operating the pipeline

| Task | Command |
|---|---|
| Initial historical backfill (2021 → latest) | `python -m polarnav backfill` |
| Daily incremental check (what the scheduler runs) | `python -m polarnav sync`; or set `POLARNAV_ENABLE_SCHEDULER=true` (02:15 UTC) |
| Cron alternative | `15 2 * * * cd /path/backend && python -m polarnav sync` |
| Trigger a sync from the UI/API | Settings → *Check NSIDC now*, or `POST /api/ingestion/sync` |
| Inspect job history | `python -m polarnav status`, `GET /api/ingestion/runs`, or Settings → Ingestion history |
| Import NSIDC files you downloaded yourself | `python -m polarnav import-local <files or folder>` (same validation; provenance `local_import`) |
| Recover from a failed run | Nothing to undo: a failed run never deletes or replaces data. Fix connectivity and run `sync` again. Partial downloads resume (`*.part`). |

A daily *check* does not mean NSIDC publishes daily. Each product's cadence is tracked separately, and
**Stale** appears only once the next publication is overdue.

### Tests

```bash
cd backend && python -m pytest          # 19 tests: parsers, live-listing formats, idempotency, re-publication,
                                        # corrupt files, blocked source, freshness, API, weather cache/limits, routing
cd frontend && npm test && npm run typecheck
```

### Offline demo

`PYTHONPATH=. python backend/scripts/make_snapshot.py && (cd frontend && npm run build:snapshot)` writes
`frontend/dist-snapshot/index.html`. It's a single file holding real API responses (all monthly fields, the
last 30 daily fields, and two preset voyages). It runs with no server and labels itself **Snapshot**.

## Repository layout

```
backend/polarnav/
  config.py            env-driven settings (prefix POLARNAV_)
  db.py                SQLAlchemy models: source_file, seaice_grid, extent_daily, ingestion_run, weather_cache
  grid.py              NSIDC EPSG:3412 25 km grid, cell areas
  adapters/http.py     directory listing parser, retrying/resuming downloader, checksums
  adapters/nsidc.py    product definitions + NetCDF/CSV/XLSX parsers with validation
  adapters/weatherapi.py
  ingestion/sync.py    idempotent sync, local import, run log
  ingestion/scheduler.py  APScheduler daily check
  services/            freshness/status, rendering (PNG + ice edge), route planning
  domain/routing_core.py  validated P134 optimiser (POLARIS, speed/fuel model)
  api/app.py           FastAPI routes + schemas
frontend/src/
  lib/api.ts           zod-validated API client (+ snapshot mode)
  components/MapView.tsx  OpenLayers map in EPSG:3412
  components/Chrome.tsx   top bar, left navigation/layers, legend, freshness strip
  components/Sections.tsx all seven sections
docs/                  ARCHITECTURE, DATA_SOURCES, API, LIMITATIONS
```

See **docs/LIMITATIONS.md** before using any output operationally.
