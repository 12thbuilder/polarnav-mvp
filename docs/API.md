# API contracts

Interactive OpenAPI docs: `GET /docs`. Times are UTC (naive ISO strings = UTC). Geometry is EPSG:3412 metres unless stated.

| Method & path | Returns |
|---|---|
| `GET /api/health` | `{status, version, time}` |
| `GET /api/status` | Per-product: `label` (Latest NSIDC data / Stale / Unavailable; never "Live"), `observations`, `first_obs`, `latest_obs`, `latest_published`, `last_checked`, `last_check_status`, `last_successful_ingestion`, `notes`; `monthly_coverage` (`covered`, `missing[]`) for 2021 → latest; `icebergs` status; `next_scheduled_check`; `live_feeds: []` |
| `GET /api/ingestion/runs?limit=` | Run history: product, trigger, started/finished, status (success / no_change / partial / failed), file counts, latest_obs_date, message |
| `POST /api/ingestion/sync` | 202; runs `sync_all` in the background |
| `GET /api/seaice/grids?preferred_only=` | `GridOut[]`: id, product, dataset_id, version, temporal, obs_date, period_label, `classification: "Observed"`, `preferred`, published_at, retrieved_at, processed_at, extent/area M km², file, origin, crs, bbox |
| `GET /api/seaice/grids/{id}/image.png` | 316×332 RGBA in EPSG:3412 (bins 15/30/50/70/90 %; land/no-data drawn as land) |
| `GET /api/seaice/grids/{id}/edge.geojson?level=0.15` | MultiLineString contour, `properties.kind = "derived"` |
| `GET /api/seaice/grids/{id}/value?x=&y=` | Concentration % in that cell (or land / no data) with lon/lat |
| `GET /api/seaice/extent?start=&end=` | `[{date, extent_mkm2}]` (G02135) |
| `GET /api/basemap/land.geojson` | Natural Earth land in EPSG:3412 |
| `GET /api/places` | Ports and stations with lon/lat and xy |
| `GET /api/icebergs` | `{status: "unavailable", reason, checked[]}` |
| `GET /api/vessels` | `{status: "unavailable", reason}` |
| `GET /api/weather/point?lat=&lon=` | 200 normalised current + 3-hourly forecast (kn, km, °C, mm) with `cache`; **503** `not_configured`; **502** provider error / rate limit |
| `POST /api/routes/plan` | Body: `origin`, `destination` (lon/lat, lat ≤ −30), `via[]` (≤5), `grid_id?`, `ship {ice_class, speed_kn, power_kw, ice_type}`. Returns `classification` ("preliminary planning assistance …"), `ice_data` provenance, `alternatives[]` (time-optimised / ice-margin / distance-optimised: distance_nm, time_h, fuel_t, ice_nm, nogo_nm, max_conc_pct, hazards[], geometry, recommended, why[], weather), `endpoint_offsets_km`, `icebergs`, `assumptions[]`. 422 on invalid input |
| `GET /api/alerts` | `[{level (informational/advisory/caution/warning/critical), what, where, time, detail, next_step}]` |
