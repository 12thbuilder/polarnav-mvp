"""NSIDC Sea Ice Polar Stereographic South grid (EPSG:3412), 25 km, 332 rows x 316 columns.
Cell-area file pss25area_v3.dat is NSIDC's own (int32, km^2 * 1000)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from pyproj import Transformer

NX, NY, CELL = 316, 332, 25_000.0
X0, Y0 = -3_950_000.0, 4_350_000.0          # upper-left corner of the grid
CRS = "EPSG:3412"
TO_XY = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
TO_LL = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
STATIC = Path(__file__).parent / "static"


def centres():
    x = X0 + CELL * (np.arange(NX) + 0.5)
    y = Y0 - CELL * (np.arange(NY) + 0.5)
    return x, y


def cell_area_km2() -> np.ndarray:
    return np.fromfile(STATIC / "pss25area_v3.dat", dtype="<i4").reshape(NY, NX) / 1000.0


def extent_and_area(conc: np.ndarray) -> tuple[float, float]:
    a = cell_area_km2()
    c = np.nan_to_num(conc)
    return float(a[c >= 0.15].sum() / 1e6), float((a * np.where(c >= 0.15, c, 0)).sum() / 1e6)
