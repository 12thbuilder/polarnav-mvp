"""WeatherAPI.com adapter (backend only; the key never reaches the browser).

Endpoint used: GET {base}/forecast.json?key=..&q=<lat>,<lon>&days=3&aqi=no&alerts=no
Field names follow WeatherAPI's public documentation; they have NOT yet been checked against a live
response because api.weatherapi.com is not reachable from the build environment and no key is
configured. Every value is labelled as provider 'current' (a model/realtime estimate) or 'forecast'.
WeatherAPI is not a marine-safety dataset (no waves, swell, currents or sea ice).
"""
from __future__ import annotations

import datetime as dt

import httpx

from ..config import get_settings
from ..db import WeatherCache, session, utcnow

KPH_TO_KN = 1 / 1.852


class NotConfigured(RuntimeError):
    pass


class ProviderError(RuntimeError):
    pass


def _kn(v):
    return None if v is None else round(v * KPH_TO_KN, 1)


def normalise(raw: dict) -> dict:
    cur, loc = raw.get("current") or {}, raw.get("location") or {}
    hours = [h for d in (raw.get("forecast") or {}).get("forecastday", []) for h in d.get("hour", [])]
    def ts(e):
        return dt.datetime.fromtimestamp(e, dt.timezone.utc).replace(tzinfo=None).isoformat() + "Z" if e else None
    return {
        "provider": "WeatherAPI.com",
        "location": {"lat": loc.get("lat"), "lon": loc.get("lon"), "name": loc.get("name") or None},
        "current": {
            "classification": "provider current conditions (model/realtime estimate, not a ship observation)",
            "valid_at": ts(cur.get("last_updated_epoch")),
            "temp_c": cur.get("temp_c"), "wind_kn": _kn(cur.get("wind_kph")), "gust_kn": _kn(cur.get("gust_kph")),
            "wind_dir_deg": cur.get("wind_degree"), "wind_dir": cur.get("wind_dir"),
            "visibility_km": cur.get("vis_km"), "precip_mm": cur.get("precip_mm"),
            "pressure_mb": cur.get("pressure_mb"), "condition": (cur.get("condition") or {}).get("text")},
        "forecast": [{"classification": "forecast", "valid_at": ts(h.get("time_epoch")), "temp_c": h.get("temp_c"),
                      "wind_kn": _kn(h.get("wind_kph")), "gust_kn": _kn(h.get("gust_kph")),
                      "wind_dir_deg": h.get("wind_degree"), "visibility_km": h.get("vis_km"),
                      "precip_mm": h.get("precip_mm"), "chance_of_snow": h.get("chance_of_snow")}
                     for h in hours[::3]],
        "units": {"temp": "°C", "wind": "kn", "visibility": "km", "precip": "mm", "pressure": "hPa"},
    }


def point(lat: float, lon: float) -> dict:
    s = get_settings()
    if not s.weatherapi_key:
        raise NotConfigured("POLARNAV_WEATHERAPI_KEY is not set")
    key = f"{round(lat, 1)},{round(lon, 1)}"
    with session() as db:
        hit = db.get(WeatherCache, key)
        if hit and utcnow() - hit.fetched_at < dt.timedelta(minutes=s.weather_cache_minutes):
            return hit.payload | {"cache": {"hit": True, "fetched_at": hit.fetched_at.isoformat() + "Z"}}
    try:
        r = httpx.get(f"{s.weatherapi_base}/forecast.json", timeout=20,
                      params={"key": s.weatherapi_key, "q": key, "days": 3, "aqi": "no", "alerts": "no"})
    except httpx.HTTPError as e:
        raise ProviderError(f"WeatherAPI unreachable: {e.__class__.__name__}") from e
    if r.status_code == 429 or (r.status_code == 403 and "quota" in r.text.lower()):
        raise ProviderError("WeatherAPI rate limit or monthly quota reached")
    if r.status_code != 200:
        code = (r.json().get("error") or {}).get("code") if r.headers.get("content-type", "").startswith("application/json") else None
        raise ProviderError(f"WeatherAPI HTTP {r.status_code}" + (f" (error {code})" if code else ""))
    data = normalise(r.json())
    fetched = utcnow()
    with session() as db:
        db.merge(WeatherCache(key=key, fetched_at=fetched, payload=data))
    return data | {"cache": {"hit": False, "fetched_at": fetched.isoformat() + "Z"}}
