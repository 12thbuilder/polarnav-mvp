"""Runtime configuration. Every value can be overridden with an environment variable
(prefix POLARNAV_) or a .env file. Secrets (WEATHERAPI_KEY) live only here, never in the
frontend bundle."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POLARNAV_", env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{BACKEND_DIR / 'var' / 'polarnav.db'}"
    data_dir: Path = BACKEND_DIR / "var" / "data"

    # NSIDC sources (official HTTPS file systems). Paths verified: G10016 v4 monthly listing
    # (user-supplied screenshot, 10 Dec 2026). G02202 v6 monthly and G10016 v4 daily listings verified
    # live on 10 Dec 2026. G02135 moved from masie_web.apps.nsidc.org (no longer answers) to
    # noaadata.apps.nsidc.org; the new CSV path was verified live on 17 Dec 2026 (data to 15 Dec 2026).
    nsidc_g10016_monthly_url: str = "https://noaadata.apps.nsidc.org/NOAA/G10016_V4/south/monthly/"
    nsidc_g10016_daily_url: str = "https://noaadata.apps.nsidc.org/NOAA/G10016_V4/south/daily/"
    daily_grid_days: int = 120                 # keep this many recent daily grids (monthly covers history)
    nsidc_g02202_monthly_url: str = "https://noaadata.apps.nsidc.org/NOAA/G02202_V6/south/monthly/"
    nsidc_g02135_daily_csv_url: str = (
        "https://noaadata.apps.nsidc.org/NOAA/G02135/south/daily/data/S_seaice_extent_daily_v4.0.csv")

    history_start: str = "2021-01-01"           # requested window: 2021 -> latest 2026
    http_timeout_s: float = 60.0
    http_retries: int = 4

    enable_scheduler: bool = False
    daily_sync_utc: str = "02:15"               # ingestion CHECK time; NSIDC publication cadence differs

    weatherapi_key: str | None = Field(default=None, repr=False)
    weatherapi_base: str = "https://api.weatherapi.com/v1"
    weather_cache_minutes: int = 30

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    Path(s.database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True) \
        if s.database_url.startswith("sqlite") else None
    return s
