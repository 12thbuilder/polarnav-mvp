# Architecture

```
NSIDC HTTPS file systems ──► adapters/http (list, download+retry+resume, sha256)
                                   │
                    adapters/nsidc (validate + parse NetCDF / CSV / XLSX)
                                   │
           ingestion/sync (idempotent; supersede on re-publication; run log) ◄── scheduler (daily 02:15 UTC) / CLI / POST /api/ingestion/sync
                                   │
     DB: source_file · seaice_grid (array on disk, original values) · extent_daily · ingestion_run · weather_cache
                                   │
     services: freshness (labels, coverage) · rendering (PNG in EPSG:3412, 15 % contour) · routes (P134 engine)
                                   │
                      api/app.py (FastAPI, Pydantic schemas) ── serves frontend/dist
                                   │
       React + TS + Vite + Tailwind · OpenLayers (EPSG:3412) · TanStack Query · zod · shadcn/ui pattern · Lucide
```

## Key decisions

| Decision | Why | Trade-off |
|---|---|---|
| Antarctic only, map in **EPSG:3412** | Every NSIDC grid is native EPSG:3412, so cells are drawn without resampling. EPSG:3995 (named in the brief) is the *Arctic* projection. | Arctic support needs a second configuration (EPSG:3411/3995) |
| **OpenLayers** (added) | Native custom-projection support; Mapbox/MapLibre are Web-Mercator-centred | Larger bundle than Leaflet |
| **SQLite** default, portable SQLAlchemy models | Zero setup for a prototype; set `POLARNAV_DATABASE_URL` for PostgreSQL | No PostGIS spatial queries yet (not needed: grids are arrays, routes are computed in memory) |
| Grids stored as `.npy` arrays + raw NetCDF kept | Original values preserved; fast reads | Disk use ≈ 0.4 MB per grid |
| **APScheduler** in-process (cron documented as alternative) | Brief: avoid queues unless needed | Single process; use cron for multi-instance deployments |
| Final CDR (G02202) preferred over NRT (G10016) for the same month | NSIDC positions G10016 as a gap-filler | NRT months are replaced automatically when the final version arrives |
| Daily layer is the default map view | Freshest NSIDC information (1-day lag) | Daily NRT is less quality-controlled; this is labelled |
| Weather only via backend, cached 30 min | Key stays server-side; respects quotas | Cached values can be up to 30 min old (the timestamp is shown) |
| Route planner reuses the validated P134 engine | Already hindcast-validated on 160 voyages | 25 km grid; no bathymetry/charted hazards |
| shadcn/ui components vendored (button, switch, tooltip) | shadcn is copy-in source by design | Fewer components than the full kit |
| Aceternity UI not used | No component improved this operational UI (brief: only where it genuinely helps) | — |
