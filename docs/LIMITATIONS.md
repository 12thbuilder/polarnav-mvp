# Incomplete features, dependencies, gaps and limitations

## Not available (and shown as such in the UI)
* **Iceberg observations.** NSIDC has no current Antarctic iceberg product. Under the NSIDC-only rule, nothing is substituted.
* **Vessel tracking.** No verified AIS source.
* **Satellite imagery** (SAR/optical). Not integrated; Historical Data shows concentration fields only.

## Needs your action
* **WeatherAPI.com key.** Set `POLARNAV_WEATHERAPI_KEY`. Until then the weather panel and route weather exposure show
  "not configured". The field mapping must be confirmed against the first live response.
* **Sea Ice Index CSV host** (`masie_web.apps.nsidc.org`) is blocked from the build environment, so daily-extent
  updates currently come from the workbook you supplied. On an unrestricted server the daily sync fetches the CSV.

## Data gaps
* Daily fields: G10016 keeps about 95 recent days online; older daily history isn't backfilled (monthly G02202 covers 2021-2026).
* Ice thickness/type isn't measured by passive microwave; routing uses the user's assumption.
* 25 km cells don't resolve leads, ridges, floe size or coastal fast ice.

## Route planning: preliminary assistance only
* No bathymetry, charted hazards, traffic schemes, protected areas or icebergs.
* Ice is one NSIDC field (a monthly mean or one day), not a forecast for the voyage period.
* Speed, POLARIS mapping and fuel are engineering assumptions (see `domain/routing_core.py`), not ship trials.
* Weather exposure is sampled at 6 points for the recommended route only, using atmospheric data.
* Not validated for navigation. Do not use as navigational instructions.

## Engineering
* SQLite by default (single process). Use PostgreSQL via `POLARNAV_DATABASE_URL` for multi-user deployments.
* Scheduler runs in-process; run one instance, or use cron.
* No authentication; place it behind your own access control if exposed publicly.
* Frontend has unit tests for formatting only; UI behaviour was checked with scripted browser screenshots, not
  an automated end-to-end suite.
* "PolarNav" name conflicts with an existing product.
