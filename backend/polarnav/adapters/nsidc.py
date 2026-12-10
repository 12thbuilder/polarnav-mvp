"""NSIDC product definitions and file parsers (the only ice/cryosphere provider in PolarNav).

Verified products (see docs/DATA_SOURCES.md):
  G02202 v6  NOAA/NSIDC CDR of Passive Microwave Sea Ice Concentration (final, science quality)
  G10016 v4  Near-real-time CDR — fills the gap after the last G02202 processing
  G02135 v4  Sea Ice Index — daily total extent (no maps used here)

NOT available from NSIDC for this use case: current Antarctic iceberg observations.
NSIDC-0350 (Ross Sea GPS buoys on 6 giant icebergs) ends in 2006 and G00874 (IIP drift tracks)
covers the North Atlantic, so the iceberg layer reports "unavailable" instead of substituting
another provider.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import get_settings
from ..grid import NX, NY, X0, Y0, CELL


@dataclass(frozen=True)
class GridProduct:
    key: str
    dataset_id: str
    version: str
    title: str
    kind: str                 # final | near_real_time
    temporal: str             # monthly
    variable: str
    filename_re: re.Pattern
    url_setting: str
    cadence_days: int         # expected publication interval, used for staleness
    publication_lag_days: int
    precedence: int           # higher wins when two products cover the same period
    url_verified: bool
    notes: list[str] = field(default_factory=list)
    year_subfolders: bool = False   # daily products are split into <base>/<YYYY>/

    @property
    def url(self) -> str:
        return getattr(get_settings(), self.url_setting)

    def period_of(self, filename: str) -> dt.date | None:
        m = self.filename_re.fullmatch(filename)
        if not m:
            return None
        d = m.group("d")
        try:
            return dt.date(int(d[:4]), int(d[4:6]), int(d[6:8]) if len(d) == 8 else 1)
        except ValueError:
            return None


G10016_MONTHLY = GridProduct(
    key="G10016_V4_MONTHLY", dataset_id="G10016", version="4",
    title="NRT NOAA/NSIDC CDR of Passive Microwave Sea Ice Concentration v4 (monthly, south)",
    kind="near_real_time", temporal="monthly", variable="cdr_seaice_conc_monthly",
    filename_re=re.compile(r"sic_pss25_(?P<d>\d{6})_(?P<sensor>[A-Za-z0-9]+)_icdr_v04r\d\d\.nc"),
    url_setting="nsidc_g10016_monthly_url", cadence_days=31, publication_lag_days=5, precedence=1,
    url_verified=True,
    notes=["The monthly folder keeps only the most recent months (Sep-Nov 2026 on 10 Dec 2026).",
           "Since 1 Jan 2025 the input is AMSR2 ('am2' in the file name)."])

G02202_MONTHLY = GridProduct(
    key="G02202_V6_MONTHLY", dataset_id="G02202", version="6",
    title="NOAA/NSIDC CDR of Passive Microwave Sea Ice Concentration v6 (monthly, south, final)",
    kind="final", temporal="monthly", variable="cdr_seaice_conc_monthly",
    filename_re=re.compile(r"sic_pss25_(?P<d>\d{6})_(?P<sensor>[A-Za-z0-9]+)_v06r\d\d\.nc"),
    url_setting="nsidc_g02202_monthly_url", cadence_days=31, publication_lag_days=8, precedence=2,
    url_verified=True,
    notes=["Verified 10 Dec 2026: 577 monthly files, Nov 1978 - Nov 2026 (Nov 2026 published 6 Dec 2026).",
           "Sensor code in the file name changes over time (n07, F08 ... F17, am2)."])

G10016_DAILY = GridProduct(
    key="G10016_V4_DAILY", dataset_id="G10016", version="4",
    title="NRT NOAA/NSIDC CDR of Passive Microwave Sea Ice Concentration v4 (daily, south)",
    kind="near_real_time", temporal="daily", variable="cdr_seaice_conc",
    filename_re=re.compile(r"sic_pss25_(?P<d>\d{8})_(?P<sensor>[A-Za-z0-9]+)_icdr_v04r\d\d\.nc"),
    url_setting="nsidc_g10016_daily_url", cadence_days=1, publication_lag_days=2, precedence=1,
    url_verified=True, year_subfolders=True,
    notes=["Verified 10 Dec 2026: folder 2026/ holds 95 daily files, latest 8 Dec 2026 (published 9 Dec).",
           "Daily NRT fields are gap-filled and less quality-controlled than the final CDR."])

GRID_PRODUCTS = {p.key: p for p in (G02202_MONTHLY, G10016_MONTHLY, G10016_DAILY)}

EXTENT_PRODUCT = dict(key="G02135_V4_DAILY_EXTENT", dataset_id="G02135", version="4",
                      title="Sea Ice Index v4 daily sea-ice extent, Southern Hemisphere",
                      cadence_days=1, publication_lag_days=2)


class ValidationError(ValueError):
    pass


def parse_sic_netcdf(path: Path, product: GridProduct) -> tuple[np.ndarray, dict]:
    """Open and validate one G02202/G10016 file. Returns (conc fraction float32 with NaN for
    land/flags/missing, selected metadata). Raises ValidationError with a reason."""
    import xarray as xr
    try:
        ds = xr.open_dataset(path)
    except Exception as e:  # noqa: BLE001 - any read failure is a validation failure
        raise ValidationError(f"not a readable NetCDF file: {e}") from e
    with ds:
        if product.variable not in ds:
            raise ValidationError(f"variable {product.variable!r} missing; has {list(ds.data_vars)}")
        v = ds[product.variable]
        arr = v.values
        if arr.ndim == 3:
            if arr.shape[0] != 1:
                raise ValidationError(f"expected one time step, got {arr.shape[0]}")
            arr = arr[0]
        if arr.shape != (NY, NX):
            raise ValidationError(f"grid shape {arr.shape} != ({NY}, {NX})")
        x, y = ds["x"].values, ds["y"].values
        if not (np.isclose(x[0], X0 + CELL / 2) and np.isclose(y[0], Y0 - CELL / 2)):
            raise ValidationError(f"grid origin {x[0]},{y[0]} is not the EPSG:3412 25 km grid")
        crs = ds["crs"].attrs if "crs" in ds else {}
        if crs and "South" not in str(crs.get("long_name", "")) + str(crs.get("srid", "")) \
                and "3412" not in str(crs):
            raise ValidationError(f"CRS is not NSIDC Polar Stereographic South: {crs.get('long_name')}")
        conc = arr.astype(np.float32)
        conc[(conc < 0) | (conc > 1)] = np.nan   # flag values live outside [0, 1]
        time = str(ds["time"].values[0])[:10] if "time" in ds else None
        meta = {"time": time, "units": v.attrs.get("units"), "long_name": v.attrs.get("long_name"),
                "crs": crs.get("long_name") or crs.get("srid"),
                "platform": ds.attrs.get("platform"), "sensor": ds.attrs.get("sensor"),
                "date_created": ds.attrs.get("date_created"), "product_version": ds.attrs.get("product_version"),
                "id": ds.attrs.get("id"), "license": ds.attrs.get("license"),
                "time_coverage_start": ds.attrs.get("time_coverage_start"),
                "time_coverage_end": ds.attrs.get("time_coverage_end"), "title": ds.attrs.get("title")}
    if np.isfinite(conc).sum() < 0.5 * conc.size:
        raise ValidationError("fewer than half of the cells hold valid values")
    return conc, {k: (str(v) if v is not None else None) for k, v in meta.items()}


def parse_extent_csv(path: Path) -> pd.DataFrame:
    """Sea Ice Index daily extent CSV (header row + units row). Missing values are -9999."""
    df = pd.read_csv(path, skipinitialspace=True, skiprows=[1])
    df.columns = [c.strip() for c in df.columns]
    need = {"Year", "Month", "Day", "Extent"}
    if not need <= set(df.columns):
        raise ValidationError(f"extent CSV columns {list(df.columns)} lack {need - set(df.columns)}")
    out = pd.DataFrame({
        "obs_date": pd.to_datetime(dict(year=df.Year, month=df.Month, day=df.Day)).dt.date,
        "extent_mkm2": pd.to_numeric(df["Extent"], errors="coerce"),
        "missing_mkm2": pd.to_numeric(df.get("Missing"), errors="coerce") if "Missing" in df else np.nan})
    out.loc[out.extent_mkm2 < 0, "extent_mkm2"] = np.nan
    return out


_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"]


def parse_extent_xlsx(path: Path) -> pd.DataFrame:
    """Sea_Ice_Index_Daily_Extent_G02135_v4.0.xlsx, sheet 'SH-Daily-Extent' (month/day rows x year columns)."""
    raw = pd.read_excel(path, sheet_name="SH-Daily-Extent", header=None)
    years = raw.iloc[0, 2:]
    raw.iloc[:, 0] = raw.iloc[:, 0].ffill()
    rows = []
    for j, y in enumerate(years, start=2):
        if not isinstance(y, (int, float)) or pd.isna(y):
            continue                                    # skip 'mean'/'median' columns
        for i in range(1, len(raw)):
            mon, day, val = raw.iloc[i, 0], raw.iloc[i, 1], raw.iloc[i, j]
            if mon not in _MONTHS or pd.isna(day) or pd.isna(val):
                continue
            try:
                d = dt.date(int(y), _MONTHS.index(mon) + 1, int(day))
            except ValueError:
                continue
            rows.append((d, float(val)))
    if not rows:
        raise ValidationError("no daily values found in workbook")
    return pd.DataFrame(rows, columns=["obs_date", "extent_mkm2"]).assign(missing_mkm2=np.nan)
