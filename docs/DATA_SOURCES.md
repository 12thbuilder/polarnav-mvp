# Data-source inventory (NSIDC only for ice)

Verified on 10 Dec 2026 against NSIDC's live HTTPS listings and real files.

| Product | What it is | Access (verified) | Coverage held | Format / CRS | Cadence | Licence | Used for |
|---|---|---|---|---|---|---|---|
| **G02202 v6** NOAA/NSIDC CDR of Passive Microwave Sea Ice Concentration (final) | Science-quality concentration (rule-based combination of NASA Team and Bootstrap). AMSR2 input since 1 Jan 2025. | `https://noaadata.apps.nsidc.org/NOAA/G02202_V6/south/monthly/`: 577 files, Nov 1978 → Nov 2026; names `sic_pss25_YYYYMM_<sensor>_v06r00.nc` (sensor n07 … F17, am2) | 2021-01 → 2026-11 (71 months, no gaps) | NetCDF4, `cdr_seaice_conc_monthly` (fraction 0-1), 332×316, EPSG:3412 | Monthly; Nov 2026 published 6 Dec 2026 | "No constraints on data access or use" (file metadata) | Monthly map, history, routing |
| **G10016 v4** Near-real-time CDR | Fills the gap after the last G02202 processing. Less quality control. | `…/G10016_V4/south/monthly/` (only the last 3 months kept) and `…/G10016_V4/south/daily/2026/` (95 files, 5 Sep → 8 Dec 2026, published next day) | Monthly Sep-Nov 2026; daily last 120 days | NetCDF4, `cdr_seaice_conc_monthly` / `cdr_seaice_conc`, EPSG:3412 | Daily (~1-day lag) | As above | Daily map (freshest), routing |
| **G02135 v4** Sea Ice Index | Daily *total* extent (one number per day). No maps used. | CSV: `https://noaadata.apps.nsidc.org/NOAA/G02135/south/daily/data/S_seaice_extent_daily_v4.0.csv` (moved from the retired `masie_web.apps.nsidc.org` host; verified 17 Dec 2026); workbook `Sea_Ice_Index_Daily_Extent_G02135_v4.0.xlsx` kept as an offline fallback | 2021-01-01 → 2026-12-08 | CSV / XLSX, M km² | Daily | NSIDC | Extent chart, sanity checks |

## Iceberg observations: not available from NSIDC

| NSIDC product checked | Why it can't be used |
|---|---|
| NSIDC-0350 *Giant Icebergs of the Ross Sea, in situ Drift and Weather* | GPS/weather stations on 6 icebergs, **2001-2006**, Ross Sea only |
| G00874 *International Ice Patrol Iceberg Drift Tracks* | **North Atlantic** (40-52° N) |

Under the NSIDC-only rule, the iceberg layer reports **Unavailable** everywhere: map, API (`/api/icebergs`),
alerts and route assumptions. Sea-ice concentration is never presented as iceberg detection.

## Consistency checks performed
* Monthly grid extent vs NSIDC's published mean of daily extents: +0.24 to +0.87 M km². The grid is always higher, as
  expected, because a monthly-mean field counts any cell that was icy during part of the month.
* Daily G10016 extent vs G02135 for the same day: 8 Dec 2026, 11.12 vs 10.78 M km²; 1 Dec 2026, 12.99 vs 12.36.
  The difference has a consistent sign and size (different algorithm and land mask).
* File validation: variable present, 332×316 shape, EPSG:3412 origin, values in [0,1] after flag removal,
  file time equals the period in the file name, at least half the cells valid. HTML error pages (a failure mode seen in
  public mirrors) are rejected.

## Non-ice sources
| Source | Status |
|---|---|
| WeatherAPI.com `/v1/forecast.json` | Host reachable (it answers 401 without a key). The adapter follows documented field names, but these are **not yet verified against a live response**. Atmospheric only: no waves, swell, currents or ice. |
| Natural Earth 1:50m land | Geography for the basemap and route land mask (not ice data) |
| Vessel positions (AIS) | None integrated |
