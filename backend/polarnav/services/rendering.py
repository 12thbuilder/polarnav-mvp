"""Map products derived from stored grids: a PNG of concentration in the grid's own CRS
(EPSG:3412, so no resampling distorts the 25 km cells) and the 15 % ice-edge contour."""
from __future__ import annotations

import io
from functools import lru_cache

import contourpy
import numpy as np
from PIL import Image

from ..grid import CELL, NX, NY, X0, Y0, centres

# Discrete, low-saturation sequential ramp (open water stays transparent). Bins in % concentration.
LAND = "#263640"
BINS = [(15, 30, "#3E5C70"), (30, 50, "#5F7F93"), (50, 70, "#8BA5B5"), (70, 90, "#B9CBD5"), (90, 101, "#E6EEF2")]


def _rgb(h: str):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def png_bytes(conc: np.ndarray) -> bytes:
    pct = np.nan_to_num(conc, nan=-1) * 100
    rgba = np.zeros((NY, NX, 4), np.uint8)
    nodata = np.isnan(conc)                    # NSIDC land / ice-shelf / no-data mask, drawn like land
    rgba[nodata] = (*_rgb(LAND), 255)
    for lo, hi, col in BINS:
        m = (pct >= lo) & (pct < hi)
        rgba[m, :3] = _rgb(col)
        rgba[m, 3] = 235
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def extent_bbox():
    return [X0, Y0 - NY * CELL, X0 + NX * CELL, Y0]   # minx, miny, maxx, maxy (EPSG:3412 metres)


def edge_geojson(conc: np.ndarray, level: float = 0.15) -> dict:
    x, y = centres()
    z = np.ma.masked_invalid(conc.astype(float))
    gen = contourpy.contour_generator(x, y, z, name="serial", line_type="Separate")
    lines = [ln.round(0).tolist() for ln in gen.lines(level) if len(ln) >= 4]
    return {"type": "FeatureCollection", "crs_note": "EPSG:3412 metres",
            "features": [{"type": "Feature",
                          "properties": {"kind": "derived", "level": level,
                                         "description": f"{int(level * 100)} % concentration contour derived from the grid"},
                          "geometry": {"type": "MultiLineString", "coordinates": lines}}]}


@lru_cache(maxsize=1)
def land_geojson() -> dict:
    """Natural Earth 1:50m land (geography, not ice data) projected to EPSG:3412, simplified."""
    import json

    from shapely.geometry import box, mapping, shape
    from shapely.ops import transform
    from shapely.validation import make_valid

    from ..grid import STATIC, TO_XY
    g = json.load(open(STATIC / "ne_land_50m.geojson"))
    feats = []
    for f in g["features"]:
        geom = make_valid(shape(f["geometry"])).intersection(box(-180, -89.99, 180, -25))
        if geom.is_empty:
            continue
        geom = transform(lambda a, b, c=None: TO_XY.transform(a, b), geom).simplify(3000)
        if geom.area > 1e8:
            feats.append({"type": "Feature", "properties": {}, "geometry": mapping(geom)})
    return {"type": "FeatureCollection", "crs_note": "EPSG:3412 metres", "features": feats}
