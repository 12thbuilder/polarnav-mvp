"""PolarNav REST API. All times are UTC. All map geometry is EPSG:3412 metres unless stated."""
from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .. import __version__
from ..adapters import weatherapi
from ..adapters.nsidc import GRID_PRODUCTS
from ..config import get_settings
from ..db import ExtentDaily, IngestionRun, SeaIceGrid, SourceFile, select, session
from ..ingestion import scheduler
from ..ingestion.sync import sync_all
from ..services import freshness, rendering, routes
from ..services.freshness import ICEBERG_STATUS


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().enable_scheduler:
        scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="PolarNav API", version=__version__, lifespan=lifespan,
              description="Antarctic sea-ice monitoring and preliminary route-planning assistance. "
                          "Ice data: NSIDC only. Not a navigational product.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["*"],
                   allow_headers=["*"])


# ------------------------------------------------------------------ schemas
class GridOut(BaseModel):
    id: int
    product: str
    dataset_id: str
    version: str
    temporal: str
    obs_date: dt.date
    period_label: str
    classification: Literal["Observed"] = "Observed"
    preferred: bool = Field(description="True when this grid is the one shown for its month (final CDR wins over NRT)")
    published_at: dt.datetime | None
    retrieved_at: dt.datetime
    processed_at: dt.datetime
    extent_mkm2: float
    area_mkm2: float
    file: str
    origin: str
    crs: str
    bbox: list[float]


class ExtentPoint(BaseModel):
    date: dt.date
    extent_mkm2: float | None


class LonLat(BaseModel):
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=-30)


class Ship(BaseModel):
    ice_class: Literal["PC1", "PC2", "PC3", "PC4", "PC5", "PC6", "PC7", "IA Super", "IA", "IB", "IC",
                       "No ice class"] = "PC5"
    speed_kn: float = Field(13.0, ge=4, le=25)
    power_kw: float = Field(9000, ge=500, le=60000)
    ice_type: Literal["new", "grey", "grey_white", "thin_fy_1", "thin_fy_2", "medium_fy_lt1m", "medium_fy",
                      "thick_fy", "second_year", "light_my", "heavy_my"] = "medium_fy"


class RouteRequest(BaseModel):
    origin: LonLat
    destination: LonLat
    via: list[LonLat] = Field(default_factory=list, max_length=5)
    grid_id: int | None = Field(None, description="Ice grid to plan on; default = latest preferred grid")
    ship: Ship = Ship()


# ------------------------------------------------------------------ helpers
def _grids(s):
    rows = s.execute(select(SeaIceGrid, SourceFile).join(SourceFile, SourceFile.id == SeaIceGrid.source_file_id)
                     .where(SeaIceGrid.status == "active").order_by(SeaIceGrid.obs_date)).all()
    prec = {k: p.precedence for k, p in GRID_PRODUCTS.items()}
    best = {}
    for g, _ in rows:
        k = (g.temporal, g.obs_date)
        if k not in best or prec[g.product] > prec[best[k].product]:
            best[k] = g
    return [GridOut(id=g.id, product=g.product, dataset_id=g.dataset_id, version=g.version, temporal=g.temporal,
                    obs_date=g.obs_date, period_label=g.obs_date.strftime("%B %Y" if g.temporal == "monthly" else "%d %b %Y"),
                    preferred=best[(g.temporal, g.obs_date)] is g,
                    published_at=g.published_at, retrieved_at=sf.retrieved_at, processed_at=g.processed_at,
                    extent_mkm2=round(g.extent_mkm2, 3), area_mkm2=round(g.area_mkm2, 3), file=sf.filename,
                    origin=sf.origin, crs=g.crs, bbox=rendering.extent_bbox()) for g, sf in rows]


def _conc(grid_id: int) -> np.ndarray:
    with session() as s:
        g = s.get(SeaIceGrid, grid_id)
        if g is None:
            raise HTTPException(404, f"grid {grid_id} not found")
        return np.load(g.array_path)


# ------------------------------------------------------------------ endpoints
@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__, "time": dt.datetime.now(dt.timezone.utc).isoformat()}


@app.get("/api/status")
def status():
    return freshness.status_report()


@app.get("/api/ingestion/runs")
def runs(limit: int = Query(30, le=200)):
    with session() as s:
        rs = s.scalars(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(limit)).all()
        return [{c.name: getattr(r, c.name) for c in r.__table__.columns} for r in rs]


@app.post("/api/ingestion/sync", status_code=202)
def trigger_sync(bg: BackgroundTasks):
    bg.add_task(sync_all, "manual")
    return {"accepted": True, "detail": "Sync started; poll /api/ingestion/runs for the result."}


@app.get("/api/seaice/grids", response_model=list[GridOut])
def grids(preferred_only: bool = False):
    with session() as s:
        out = _grids(s)
    return [g for g in out if g.preferred] if preferred_only else out


@app.get("/api/seaice/grids/{grid_id}/image.png")
def grid_png(grid_id: int):
    return Response(rendering.png_bytes(_conc(grid_id)), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/seaice/grids/{grid_id}/edge.geojson")
def grid_edge(grid_id: int, level: float = Query(0.15, ge=0.05, le=0.95)):
    return rendering.edge_geojson(_conc(grid_id), level)


@app.get("/api/seaice/grids/{grid_id}/value")
def grid_value(grid_id: int, x: float, y: float):
    from ..grid import CELL, NX, NY, X0, Y0, TO_LL
    c = _conc(grid_id)
    j, i = int((x - X0) // CELL), int((Y0 - y) // CELL)
    if not (0 <= i < NY and 0 <= j < NX):
        return {"inside_grid": False}
    lon, lat = TO_LL.transform(x, y)
    v = c[i, j]
    return {"inside_grid": True, "lon": round(lon, 3), "lat": round(lat, 3), "row": i, "col": j,
            "concentration_pct": None if np.isnan(v) else round(float(v) * 100, 1),
            "cell": "land or no data" if np.isnan(v) else "ocean"}


@app.get("/api/seaice/extent", response_model=list[ExtentPoint])
def extent(start: dt.date = dt.date(2021, 1, 1), end: dt.date | None = None):
    with session() as s:
        q = select(ExtentDaily).where(ExtentDaily.obs_date >= start)
        if end:
            q = q.where(ExtentDaily.obs_date <= end)
        return [ExtentPoint(date=r.obs_date, extent_mkm2=r.extent_mkm2)
                for r in s.scalars(q.order_by(ExtentDaily.obs_date))]


@app.get("/api/basemap/land.geojson")
def land():
    return rendering.land_geojson()


@app.get("/api/places")
def places():
    from ..grid import TO_XY
    return [{"id": k, **v, "xy": [round(c) for c in TO_XY.transform(v["lon"], v["lat"])]}
            for k, v in routes.PLACES.items()]


@app.get("/api/icebergs")
def icebergs():
    return {"status": "unavailable", "observations": [], **ICEBERG_STATUS}


@app.get("/api/vessels")
def vessels():
    return {"status": "unavailable", "observations": [],
            "reason": "No verified vessel-position (AIS) source is integrated."}


@app.get("/api/weather/point")
def weather_point(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    try:
        return weatherapi.point(lat, lon)
    except weatherapi.NotConfigured as e:
        raise HTTPException(503, {"status": "not_configured", "detail": str(e)})
    except weatherapi.ProviderError as e:
        raise HTTPException(502, {"status": "unavailable", "detail": str(e)})


@app.post("/api/routes/plan")
def plan_route(req: RouteRequest):
    with session() as s:
        gs = [g for g in _grids(s) if g.preferred and g.temporal == "monthly"]
    if not gs:
        raise HTTPException(409, "No sea-ice grid has been ingested yet; run a sync first.")
    gid = req.grid_id or gs[-1].id
    try:
        return routes.plan((req.origin.lon, req.origin.lat), (req.destination.lon, req.destination.lat),
                           [(v.lon, v.lat) for v in req.via], gid, req.ship.model_dump())
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.get("/api/alerts")
def alerts():
    """Data-status alerts. Route hazards are returned with each route plan."""
    rep = freshness.status_report()
    out = []
    now = rep["generated_at"].isoformat() + "Z"
    for p in rep["products"]:
        if p["last_check_status"] == "failed":
            out.append({"level": "advisory", "what": f"Last {p['dataset_id']} check failed",
                        "where": p.get("source_url") or "NSIDC", "time": p["last_checked"],
                        "detail": (p["last_check_message"] or "")[:300],
                        "next_step": "Showing the last successfully ingested data. Check network access to NSIDC."})
        if p["label"] == "Stale":
            out.append({"level": "caution", "what": f"{p['dataset_id']} data is stale",
                        "where": "Southern Hemisphere", "time": p["latest_obs"],
                        "detail": f"Latest observation {p['latest_obs']}.",
                        "next_step": "Do not rely on this layer for current conditions."})
    if rep["monthly_coverage"]["missing"]:
        out.append({"level": "informational", "what": f"{len(rep['monthly_coverage']['missing'])} months missing "
                    "in the 2021–2026 window", "where": "Sea-ice history", "time": now,
                    "detail": "Months not yet retrieved from NSIDC.", "next_step": "Run a backfill sync."})
    out.append({"level": "informational", "what": "Iceberg observations unavailable", "where": "Southern Ocean",
                "time": now, "detail": ICEBERG_STATUS["reason"],
                "next_step": "Use official ice-service iceberg warnings on board."})
    if not get_settings().weatherapi_key:
        out.append({"level": "informational", "what": "Weather provider not configured", "where": "Server",
                    "time": now, "detail": "POLARNAV_WEATHERAPI_KEY is not set.",
                    "next_step": "Add a WeatherAPI.com key to the backend .env file."})
    return out


# Serve the built frontend (frontend/dist) from the same process when present.
from pathlib import Path as _P  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

_DIST = _P(__file__).resolve().parents[3] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="frontend")
