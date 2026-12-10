"""Ice-aware voyage optimisation (validated P134 engine, reused unchanged apart from imports).

Grid: NSIDC 25 km polar-stereographic grid (EPSG:3412), extended 86 rows northward
so the departure port (Cape Town) is inside the domain.  Outside the NSIDC domain
sea ice is zero (it never reaches 40 S) and land comes from Natural Earth 1:50m.

Ship performance
  * POLARIS (IMO MSC.1/Circ.1519): Risk Index Outcome RIO = sum(C_i * RIV_i), with
    C in tenths.  RIO >= 0 -> normal operation; -10 <= RIO < 0 -> elevated risk,
    speed capped (PC1 11 kn, PC2 8 kn, PC3-PC5 5 kn, below PC5 3 kn);
    RIO < -10 -> operation subject to special consideration: treated as no-go.
  * Speed in pack ice: v = v_ow * (1 - a_class * c^2) (resistance grows roughly with
    the square of concentration; a_class encodes hull/power capability and is a
    tunable parameter, not a measured constant), then capped by POLARIS.
  * Fuel: engine load = max((v/v_design)^3, icebreaking load 0.5+0.5c in ice >= 15 %),
    fuel = hours * load * P_installed * SFOC.

Optimiser: Dijkstra on a 16-connected graph (8 neighbours + knight moves, which
removes the 45-degree zig-zag bias of grid paths); edge cost = travel time, using
true (scale-corrected) distances; optional penalty for iceberg risk.
"""
from __future__ import annotations

import json
import os

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from ..grid import NX, NY, CELL, X0, Y0, TO_XY, TO_LL, STATIC

EXTRA = 86
GNY = NY + EXTRA
GY0 = Y0 + EXTRA * CELL
KN = 1852.0 / 3600.0

ICE_TYPES = ["ice_free", "new", "grey", "grey_white", "thin_fy_1", "thin_fy_2",
             "medium_fy_lt1m", "medium_fy", "thick_fy", "second_year", "light_my", "heavy_my"]
RIV = {  # IMO MSC.1/Circ.1519 Table 1.3 (columns in ICE_TYPES order)
    "PC1": [3, 3, 3, 3, 2, 2, 2, 2, 2, 2, 1, 1],
    "PC2": [3, 3, 3, 3, 2, 2, 2, 2, 2, 1, 1, 0],
    "PC3": [3, 3, 3, 3, 2, 2, 2, 2, 2, 1, 0, -1],
    "PC4": [3, 3, 3, 3, 2, 2, 2, 2, 1, 0, -1, -2],
    "PC5": [3, 3, 3, 3, 2, 2, 1, 1, 0, -1, -2, -2],
    "PC6": [3, 2, 2, 2, 2, 1, 1, 0, -1, -2, -3, -3],
    "PC7": [3, 2, 2, 2, 1, 1, 0, -1, -2, -3, -3, -3],
    "IA Super": [3, 2, 2, 2, 2, 1, 1, 0, -1, -2, -3, -4],
    "IA": [3, 2, 2, 2, 1, 0, -1, -2, -3, -4, -5, -6],
    "IB": [3, 2, 2, 1, 0, -1, -2, -3, -4, -5, -6, -6],
    "IC": [3, 2, 1, 0, -1, -2, -3, -4, -5, -6, -7, -8],
    "No ice class": [3, 1, 0, -1, -2, -3, -4, -5, -6, -7, -8, -8],
}
POLARIS_CAP_KN = {"PC1": 11, "PC2": 8, "PC3": 5, "PC4": 5, "PC5": 5}  # others: 3 kn
ICE_PENALTY_A = {"PC1": .55, "PC2": .60, "PC3": .65, "PC4": .70, "PC5": .75, "PC6": .80, "PC7": .85,
                 "IA Super": .85, "IA": .90, "IB": .92, "IC": .94, "No ice class": .97}

PORTS = {"Cape Town": (18.43, -33.905)}
STATIONS = {"Maitri": (11.736, -70.766), "Bharati": (76.187, -69.408)}


def grid_xy_ext():
    x = X0 + CELL * (np.arange(NX) + 0.5)
    y = GY0 - CELL * (np.arange(GNY) + 0.5)
    return np.meshgrid(x, y)


def scale_factor(lat_deg):
    """Point scale factor of polar stereographic (sphere approx.), true at 70 S."""
    return (1 + np.sin(np.deg2rad(70))) / (1 + np.sin(np.deg2rad(np.abs(lat_deg))))


def build_land_mask(nsidc_land: np.ndarray, geojson=str(STATIC / "ne_land_50m.geojson")):
    import rasterio.features
    from rasterio.transform import from_origin
    from shapely.geometry import shape, box
    from shapely.ops import transform as stransform
    from shapely.validation import make_valid

    g = json.load(open(geojson))
    clip = box(-180, -89.999, 180, -15)
    proj = lambda x, y, z=None: TO_XY.transform(x, y)
    geoms = []
    for f in g["features"]:
        geom = make_valid(shape(f["geometry"])).intersection(clip)
        if not geom.is_empty:
            geoms.append(stransform(proj, geom))
    tr = from_origin(X0, GY0, CELL, CELL)
    ne = rasterio.features.rasterize(geoms, out_shape=(GNY, NX), transform=tr, all_touched=False).astype(bool)
    land = ne.copy()
    land[EXTRA:] = nsidc_land          # inside NSIDC domain: use the data set's own mask
    return land


def extend(field: np.ndarray, fill=0.0):
    out = np.full((GNY, NX), fill, np.float32)
    out[EXTRA:] = field
    return out


class ShipProfile:
    def __init__(self, ice_class="PC5", v_ow_kn=13.0, power_kw=9000.0, sfoc_g_kwh=200.0,
                 ice_type="medium_fy"):
        self.ice_class, self.v_ow, self.power, self.sfoc, self.ice_type = ice_class, v_ow_kn, power_kw, sfoc_g_kwh, ice_type

    def speed_kn(self, c):
        """Achievable speed (kn) in concentration c (0..1); NaN = no-go under POLARIS."""
        c = np.nan_to_num(np.asarray(c, float))
        riv = RIV[self.ice_class]
        rio = (10 - 10 * c) * riv[0] + 10 * c * riv[ICE_TYPES.index(self.ice_type)]
        v = self.v_ow * (1 - ICE_PENALTY_A[self.ice_class] * c ** 2)
        cap = POLARIS_CAP_KN.get(self.ice_class, 3)
        v = np.where(rio < 0, np.minimum(v, cap), v)
        return np.where(rio < -10, np.nan, v), rio

    def fuel_t(self, hours, v, c):
        load = np.maximum((v / self.v_ow) ** 3, np.where(c >= 0.15, 0.5 + 0.5 * c, 0.15))
        return float(np.sum(hours * np.minimum(load, 1.0) * self.power * self.sfoc) / 1e6)


def _shift(a, p, q):
    """out[i, j] = a[i+p, j+q] (False outside the grid)."""
    out = np.zeros_like(a)
    H, W = a.shape
    out[max(0, -p):H - max(0, p), max(0, -q):W - max(0, q)] = a[max(0, p):H - max(0, -p) or None,
                                                                max(0, q):W - max(0, -q) or None]
    return out


_OFFS = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1),
         (-2, -1), (-2, 1), (2, -1), (2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2)]


class Router:
    def __init__(self, land_ext: np.ndarray):
        self.land = land_ext
        gx, gy = grid_xy_ext()
        self.lon, self.lat = TO_LL.transform(gx, gy)
        self.k = scale_factor(self.lat)

    def cell_of(self, lon, lat):
        x, y = TO_XY.transform(lon, lat)
        return int((GY0 - y) // CELL), int((x - X0) // CELL)

    def nearest_water(self, lon, lat, passable):
        i, j = self.cell_of(lon, lat)
        ii, jj = np.where(passable)
        d = (ii - i) ** 2 + (jj - j) ** 2
        n = np.argmin(d)
        return int(ii[n]), int(jj[n])

    def _graph(self, cost_per_m):
        """cost_per_m: (GNY,NX) seconds per true metre (inf = blocked)."""
        H, W = cost_per_m.shape
        idx = np.arange(H * W).reshape(H, W)
        rows, cols, w = [], [], []
        ok = np.isfinite(cost_per_m)
        for di, dj in _OFFS:
            a = (slice(max(0, -di), H - max(0, di)), slice(max(0, -dj), W - max(0, dj)))
            b = (slice(max(0, di), H + min(0, di) or None), slice(max(0, dj), W + min(0, dj) or None))
            valid = ok[a] & ok[b]
            si, sj = int(np.sign(di)), int(np.sign(dj))
            if abs(di) + abs(dj) == 3:    # knight move: both cells the segment crosses must be open
                m1 = (si, 0) if abs(di) == 2 else (0, sj)
                valid &= _shift(ok, *m1)[a] & _shift(ok, si, sj)[a]
            elif abs(di) + abs(dj) == 2:  # diagonal: no corner cutting through land
                valid &= _shift(ok, di, 0)[a] & _shift(ok, 0, dj)[a]
            step = CELL * np.hypot(di, dj)
            ka, kb = self.k[a], self.k[b]
            cost = 0.5 * (cost_per_m[a] + cost_per_m[b]) * step * 0.5 * (1 / ka + 1 / kb)
            rows.append(idx[a][valid]); cols.append(idx[b][valid]); w.append(cost[valid])
        r, c, ww = map(np.concatenate, (rows, cols, w))
        return coo_matrix((ww, (r, c)), shape=(H * W, H * W)).tocsr()

    def route(self, start_ij, end_ij, cost_per_m):
        G = self._graph(cost_per_m)
        W = cost_per_m.shape[1]
        s, e = start_ij[0] * W + start_ij[1], end_ij[0] * W + end_ij[1]
        dist, pred = dijkstra(G, indices=s, return_predecessors=True)
        if not np.isfinite(dist[e]):
            return None
        path = [e]
        while path[-1] != s:
            path.append(pred[path[-1]])
        path = np.array(path[::-1])
        return np.column_stack([path // W, path % W])

    def evaluate(self, path, conc_ext, ship: ShipProfile, berg_risk=None):
        """Walk the path with the *given* ice field; returns distance, time, fuel, ice stats."""
        i, j = path[:, 0], path[:, 1]
        gx, gy = grid_xy_ext()
        x, y = gx[i, j], gy[i, j]
        seg = np.hypot(np.diff(x), np.diff(y)) / (0.5 * (self.k[i[1:], j[1:]] + self.k[i[:-1], j[:-1]]))
        c = 0.5 * (conc_ext[i[1:], j[1:]] + conc_ext[i[:-1], j[:-1]])
        v, rio = ship.speed_kn(c)
        nogo = np.isnan(v)
        v = np.where(nogo, 1.0, v)               # beset / escort-dependent: 1 kn
        hours = seg / (v * KN) / 3600
        out = {"distance_nm": float(seg.sum() / 1852), "hours": float(hours.sum()),
               "days": float(hours.sum() / 24), "fuel_t": ship.fuel_t(hours, v, c),
               "ice_nm": float(seg[c >= 0.15].sum() / 1852), "nogo_nm": float(seg[nogo].sum() / 1852),
               "max_conc": float(c.max()), "min_rio": float(np.min(rio))}
        if berg_risk is not None:
            out["berg_exposure"] = float(np.sum(seg / 1852 * 0.5 * (berg_risk[i[1:], j[1:]] + berg_risk[i[:-1], j[:-1]])))
        return out

    def lonlat(self, path):
        return np.column_stack([self.lon[path[:, 0], path[:, 1]], self.lat[path[:, 0], path[:, 1]]])


def time_cost(conc_ext, land, ship: ShipProfile, berg_risk=None, berg_weight=0.0):
    v, _ = ship.speed_kn(conc_ext)
    c = 1.0 / (v * KN)
    if berg_risk is not None and berg_weight > 0:
        c = c * (1 + berg_weight * berg_risk)
    c[land] = np.inf
    return np.where(np.isnan(c), np.inf, c)
