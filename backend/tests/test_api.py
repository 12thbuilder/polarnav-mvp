import datetime as dt
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from conftest import FIX


@pytest.fixture
def client():
    from polarnav.ingestion.sync import import_local_files
    import_local_files(sorted(Path(FIX).glob("*.nc")) + [Path(FIX) / "S_seaice_extent_daily_fixture.csv"])
    from polarnav.api.app import app
    with TestClient(app) as c:
        yield c


def test_status_reports_coverage_and_never_live(client):
    r = client.get("/api/status").json()
    g = {p["key"]: p for p in r["products"]}["G10016_V4_MONTHLY"]
    assert g["observations"] == 3 and g["latest_obs"] == "2026-11-01"
    assert g["label"] in ("Latest NSIDC data", "Stale")
    assert r["live_feeds"] == [] and "Live" not in str([p["label"] for p in r["products"]])
    assert r["window"]["available_through"] == "2026-11-01"
    assert "2021-01" in r["monthly_coverage"]["missing"]          # honest gap, not filled
    assert r["icebergs"]["label"] == "Unavailable"


def test_freshness_classification():
    from polarnav.services.freshness import classify
    nov = dt.date(2026, 11, 1)
    assert classify(nov, 31, 5, dt.date(2026, 12, 10)) == "Latest NSIDC data"
    assert classify(nov, 31, 5, dt.date(2027, 2, 1)) == "Stale"
    assert classify(None, 31, 5, dt.date(2026, 12, 10)) == "Unavailable"


def test_grids_png_edge_value(client):
    gs = client.get("/api/seaice/grids").json()
    assert len(gs) == 3 and all(g["classification"] == "Observed" for g in gs)
    nov = gs[-1]
    png = client.get(f"/api/seaice/grids/{nov['id']}/image.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    edge = client.get(f"/api/seaice/grids/{nov['id']}/edge.geojson").json()
    assert edge["features"][0]["properties"]["kind"] == "derived"
    assert len(edge["features"][0]["geometry"]["coordinates"]) > 0
    v = client.get(f"/api/seaice/grids/{nov['id']}/value", params={"x": 0, "y": 1_500_000}).json()
    assert v["inside_grid"] and -80 < v["lat"] < -60


def test_icebergs_vessels_unavailable(client):
    assert client.get("/api/icebergs").json()["status"] == "unavailable"
    assert client.get("/api/vessels").json()["status"] == "unavailable"


def test_weather_not_configured(client):
    r = client.get("/api/weather/point", params={"lat": -60, "lon": 20})
    assert r.status_code == 503 and r.json()["detail"]["status"] == "not_configured"


@respx.mock
def test_weather_parsing_and_cache(client, monkeypatch):
    from polarnav import config
    monkeypatch.setenv("POLARNAV_WEATHERAPI_KEY", "test-key")
    config.get_settings.cache_clear()
    body = {"location": {"lat": -60.0, "lon": 20.0, "name": ""},
            "current": {"last_updated_epoch": 1796900000, "temp_c": -1.5, "wind_kph": 55.6, "gust_kph": 74.1,
                        "wind_degree": 250, "wind_dir": "WSW", "vis_km": 4.0, "precip_mm": 0.3,
                        "pressure_mb": 978.0, "condition": {"text": "Light snow"}},
            "forecast": {"forecastday": [{"hour": [{"time_epoch": 1796900000 + 3600 * h, "temp_c": -2,
                                                    "wind_kph": 60, "gust_kph": 80, "wind_degree": 240,
                                                    "vis_km": 3, "precip_mm": 0.1, "chance_of_snow": 70}
                                                   for h in range(24)]}]}}
    route = respx.get("https://api.weatherapi.com/v1/forecast.json").mock(return_value=httpx.Response(200, json=body))
    a = client.get("/api/weather/point", params={"lat": -60, "lon": 20}).json()
    assert a["current"]["wind_kn"] == 30.0 and a["units"]["wind"] == "kn" and a["cache"]["hit"] is False
    assert a["forecast"][0]["classification"] == "forecast"
    b = client.get("/api/weather/point", params={"lat": -60, "lon": 20}).json()
    assert b["cache"]["hit"] is True and route.call_count == 1
    respx.get("https://api.weatherapi.com/v1/forecast.json").mock(return_value=httpx.Response(429))
    c = client.get("/api/weather/point", params={"lat": -50, "lon": 20})
    assert c.status_code == 502 and "rate limit" in c.json()["detail"]["detail"]


def test_route_plan(client):
    req = {"origin": {"lon": 18.43, "lat": -33.905}, "destination": {"lon": 76.187, "lat": -69.408},
           "ship": {"ice_class": "PC5"}}
    r = client.post("/api/routes/plan", json=req)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["classification"].startswith("preliminary planning assistance")
    alts = {a["key"]: a for a in j["alternatives"]}
    assert set(alts) == {"fastest", "margin", "shortest"}
    assert sum(a["recommended"] for a in alts.values()) == 1
    assert 2700 < alts["shortest"]["distance_nm"] < 3100         # Cape Town -> Prydz Bay great-circle-ish
    assert alts["shortest"]["distance_nm"] <= alts["fastest"]["distance_nm"] + 1
    assert alts["fastest"]["time_h"] <= alts["shortest"]["time_h"] + 0.1
    assert j["ice_data"]["observation_period"] == "2026-11"
    assert j["icebergs"]["status"] == "unavailable"
    rec = next(a for a in j["alternatives"] if a["recommended"])
    assert rec["weather"]["status"] == "not_configured" and rec["why"]
    bad = client.post("/api/routes/plan", json={**req, "origin": {"lon": 18, "lat": 10}})
    assert bad.status_code == 422                                   # validated at the boundary


def test_alerts(client):
    a = client.get("/api/alerts").json()
    assert any("Iceberg observations unavailable" == x["what"] for x in a)
    assert all({"level", "what", "where", "time", "next_step"} <= set(x) for x in a)


def test_route_recommendation_explained_on_every_grid(client):
    """Regression: the explanation must be built for both recommendation branches (fastest / margin)."""
    gs = client.get("/api/seaice/grids").json()
    for g in gs:
        r = client.post("/api/routes/plan", json={"origin": {"lon": 18.43, "lat": -33.905},
                        "destination": {"lon": 11.736, "lat": -70.766}, "grid_id": g["id"]})
        assert r.status_code == 200, r.text
        rec = [a for a in r.json()["alternatives"] if a["recommended"]]
        assert len(rec) == 1 and rec[0]["why"] and "h" in rec[0]["why"][0]
