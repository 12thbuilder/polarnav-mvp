"""Capture real API responses into frontend/snapshot/snapshot.json for the offline demo build
(npm run build:snapshot). Nothing is invented: every value is a response of this backend at capture time.
Included: all monthly fields 2021-2026, the most recent 30 daily fields, two preset voyages."""
import base64
import datetime as dt
import json
from pathlib import Path

from fastapi.testclient import TestClient

from polarnav.api.app import app

OUT = Path(__file__).resolve().parents[2] / "frontend" / "snapshot" / "snapshot.json"
c = TestClient(app)
grids = c.get("/api/seaice/grids").json()
monthly = [g for g in grids if g["temporal"] == "monthly" and g["preferred"]]
daily = [g for g in grids if g["temporal"] == "daily" and g["preferred"]][-30:]
keep = monthly + daily
resp = {p: c.get(p).json() for p in ["/api/status", "/api/seaice/extent", "/api/alerts", "/api/places",
                                     "/api/ingestion/runs", "/api/basemap/land.geojson", "/api/icebergs", "/api/vessels"]}
resp["/api/seaice/grids"] = keep
w = c.get("/api/weather/point", params={"lat": -60, "lon": 20})
resp["/api/weather/point"] = {"__error__": {"status": w.status_code, "body": w.json()}} if w.status_code != 200 else w.json()
images = {}
for g in keep:
    images[str(g["id"])] = "data:image/png;base64," + base64.b64encode(c.get(f"/api/seaice/grids/{g['id']}/image.png").content).decode()
    resp[f"/api/seaice/grids/{g['id']}/edge.geojson"] = c.get(f"/api/seaice/grids/{g['id']}/edge.geojson").json()
latest_daily = daily[-1]["id"]
routes = {}
for dest, ll in {"bharati": (76.187, -69.408), "maitri": (11.736, -70.766)}.items():
    r = c.post("/api/routes/plan", json={"origin": {"lon": 18.43, "lat": -33.905},
                                         "destination": {"lon": ll[0], "lat": ll[1]}, "grid_id": latest_daily})
    r.raise_for_status()
    routes[f"cape_town->{dest}"] = r.json()
snap = {"taken_at": dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat(), "responses": resp,
        "images": images, "routes": routes}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(snap, separators=(",", ":"), default=str))
print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB): {len(monthly)} monthly + {len(daily)} daily fields")
