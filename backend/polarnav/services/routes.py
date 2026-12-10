"""Route alternatives on an NSIDC sea-ice grid. Preliminary planning assistance only.

Uses the validated P134 engine (Dijkstra, 16-neighbour, true distances, IMO POLARIS limits).
Three alternatives are always produced so the navigator can compare:
  fastest    - minimum estimated time through the monthly-mean ice
  margin     - extra cost for concentration (time x (1 + 4c)), i.e. prefers open water
  shortest   - shortest navigable distance ignoring ice, then sailed through the same ice
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache

import numpy as np

from ..adapters import weatherapi
from ..db import SeaIceGrid, SourceFile, session
from ..domain import routing_core as R
from ..grid import TO_LL, TO_XY

PLACES = {
    "cape_town": {"name": "Cape Town", "lon": 18.43, "lat": -33.905, "kind": "port"},
    "maitri": {"name": "Maitri station", "lon": 11.736, "lat": -70.766, "kind": "station"},
    "bharati": {"name": "Bharati station", "lon": 76.187, "lat": -69.408, "kind": "station"},
}

ASSUMPTIONS = [
    "Ice is a single NSIDC field (a monthly mean or one day), not a forecast of conditions during the voyage.",
    "25 km cells: leads, ridges, floe size and fast ice near the coast are not resolved.",
    "Ice thickness/type is not in passive-microwave data; it is the user-selected assumption.",
    "Speed in ice v = v_ow(1 - a*c^2) with a class-dependent coefficient (engineering assumption, not ship trials).",
    "Ship limits: IMO POLARIS (MSC.1/Circ.1519) risk index; RIO < -10 is treated as not navigable.",
    "Fuel: engine load x installed power x 200 g/kWh (estimate).",
    "No iceberg observations are available from NSIDC, so icebergs are NOT considered.",
    "Bathymetry, charted hazards, traffic separation and protected areas are NOT included.",
    "Routes end at the nearest navigable 25 km cell to the requested point.",
]


@lru_cache(maxsize=4)
def _land_and_router(grid_id: int):
    with session() as s:
        g = s.get(SeaIceGrid, grid_id)
        conc = np.load(g.array_path)
    land = R.build_land_mask(np.isnan(conc))
    return land, R.Router(land)


def _ll(path, router):
    return router.lonlat(path)


def _sample_weather(lonlat: np.ndarray, n: int = 6) -> dict:
    idx = np.linspace(0, len(lonlat) - 1, n).astype(int)
    try:
        pts = [weatherapi.point(float(lonlat[i, 1]), float(lonlat[i, 0])) for i in idx]
    except weatherapi.NotConfigured:
        return {"status": "not_configured", "detail": "Weather provider not configured on the server."}
    except weatherapi.ProviderError as e:
        return {"status": "unavailable", "detail": str(e)}
    winds = [p["current"]["wind_kn"] for p in pts if p["current"]["wind_kn"] is not None]
    vis = [p["current"]["visibility_km"] for p in pts if p["current"]["visibility_km"] is not None]
    fc = [h["wind_kn"] for p in pts for h in p["forecast"] if h["wind_kn"] is not None]
    return {"status": "ok", "classification": "provider current + forecast at sampled points",
            "points": len(pts), "max_wind_kn_now": max(winds) if winds else None,
            "min_visibility_km_now": min(vis) if vis else None,
            "max_wind_kn_forecast_72h": max(fc) if fc else None}


def plan(origin: tuple[float, float], destination: tuple[float, float], via: list[tuple[float, float]],
         grid_id: int, ship: dict) -> dict:
    with session() as s:
        g = s.get(SeaIceGrid, grid_id)
        if g is None:
            raise LookupError(f"grid {grid_id} not found")
        sf = s.get(SourceFile, g.source_file_id)
        conc = np.load(g.array_path)
        temporal = g.temporal
        grid_meta = {"grid_id": g.id, "temporal": g.temporal, "product": g.product, "dataset_id": g.dataset_id, "version": g.version,
                     "observation_period": g.obs_date.isoformat()[:7] if g.temporal == "monthly" else g.obs_date.isoformat(), "published_at": g.published_at,
                     "retrieved_at": sf.retrieved_at, "file": sf.filename, "origin": sf.origin}
    land, router = _land_and_router(grid_id)
    conc_ext = np.where(land, 0, R.extend(np.nan_to_num(conc)))
    sp = R.ShipProfile(ice_class=ship.get("ice_class", "PC5"), v_ow_kn=ship.get("speed_kn", 13.0),
                       power_kw=ship.get("power_kw", 9000.0), ice_type=ship.get("ice_type", "medium_fy"))
    navigable = ~land
    stops = [origin, *via, destination]
    cells = [router.nearest_water(lon, lat, navigable) for lon, lat in stops]
    offsets_km = []
    for (lon, lat), (i, j) in zip(stops, cells):
        x, y = TO_XY.transform(lon, lat)
        gx, gy = R.grid_xy_ext()
        offsets_km.append(round(float(np.hypot(gx[i, j] - x, gy[i, j] - y) / 1e3), 1))

    base_time = R.time_cost(conc_ext, land, sp)
    costs = {"fastest": base_time,
             "margin": base_time * (1 + 4 * conc_ext),
             "shortest": np.where(land, np.inf, 1.0)}
    labels = {"fastest": "Time-optimised", "margin": "Ice-margin optimised",
              "shortest": "Distance-optimised (ice-blind)"}
    out = []
    for key, c in costs.items():
        c = c.copy()
        for cell in cells:                       # endpoints must be enterable
            c[cell] = 1.0 / (sp.v_ow * R.KN)
        legs = []
        for a, b in zip(cells[:-1], cells[1:]):
            p = router.route(a, b, np.where(np.isfinite(c), c, np.inf))
            if p is None:
                legs = None
                break
            legs.append(p if not legs else p[1:])
        if legs is None:
            out.append({"key": key, "label": labels[key], "feasible": False,
                        "reason": "No path stays within this ship's POLARIS limits."})
            continue
        path = np.vstack(legs)
        ev = router.evaluate(path, conc_ext, sp)
        lonlat = _ll(path, router)
        gx, gy = R.grid_xy_ext()
        xy = np.column_stack([gx[path[:, 0], path[:, 1]], gy[path[:, 0], path[:, 1]]])
        cseg = conc_ext[path[:, 0], path[:, 1]]
        hazards = []
        if ev["nogo_nm"] > 0:
            hazards.append({"level": "warning", "text": f"{ev['nogo_nm']:.0f} nm where ice exceeds the "
                            f"{sp.ice_class} POLARIS limit (RIO < -10)."})
        close = int((cseg >= 0.7).sum())
        if close:
            hazards.append({"level": "caution", "text": f"Route crosses about {close * 25} km of close pack "
                            f"(>= 70 % concentration, {'monthly mean' if temporal == 'monthly' else 'daily field'})."})
        out.append({"key": key, "label": labels[key], "feasible": True,
                    "distance_nm": round(ev["distance_nm"], 1), "time_h": round(ev["hours"], 1),
                    "fuel_t": round(ev["fuel_t"], 1), "ice_nm": round(ev["ice_nm"], 1),
                    "nogo_nm": round(ev["nogo_nm"], 1), "max_conc_pct": round(ev["max_conc"] * 100),
                    "hazards": hazards,
                    "geometry": {"type": "LineString", "crs": "EPSG:3412",
                                 "coordinates": xy[::2].round(0).tolist() + [xy[-1].round(0).tolist()]},
                    "waypoints_lonlat": lonlat[::8].round(3).tolist() + [lonlat[-1].round(3).tolist()],
                    "_lonlat": lonlat})
    feas = [r for r in out if r["feasible"]]
    rec = None
    if feas:
        safe = [r for r in feas if r["nogo_nm"] == 0] or feas
        rec = min(safe, key=lambda r: r["time_h"])
        fastest = rec
        why = [f"Lowest estimated time among routes without POLARIS limit exceedance ({rec['time_h']:.0f} h)."]
        mg = next((r for r in feas if r["key"] == "margin"), None)
        if mg and mg is not rec and mg["nogo_nm"] == 0 and mg["time_h"] <= fastest["time_h"] * 1.03 \
                and mg["ice_nm"] < fastest["ice_nm"]:
            rec = mg                                # near-equal time, less ice: prefer the margin route
            why = [f"Within 3 % of the fastest time ({mg['time_h']:.0f} h vs {fastest['time_h']:.0f} h) but with "
                   f"{mg['ice_nm']:.0f} nm in ice instead of {fastest['ice_nm']:.0f} nm."]
        rec["recommended"] = True
        rec["why"] = why
        rec["weather"] = _sample_weather(rec["_lonlat"])
    for r in out:
        r.pop("_lonlat", None)
        r.setdefault("recommended", False)
    return {"classification": "preliminary planning assistance - not navigational instructions",
            "computed_at": dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
            "ice_data": grid_meta, "ship": {"ice_class": sp.ice_class, "open_water_speed_kn": sp.v_ow,
                                            "power_kw": sp.power, "assumed_ice_type": sp.ice_type},
            "endpoint_offsets_km": offsets_km, "alternatives": out,
            "icebergs": {"status": "unavailable", "detail": "No NSIDC iceberg observations; not considered."},
            "assumptions": ASSUMPTIONS}


def to_lonlat(x: float, y: float):
    return TO_LL.transform(x, y)
