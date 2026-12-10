import os
import pytest

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own database and data folder."""
    monkeypatch.setenv("POLARNAV_DATABASE_URL", f"sqlite:///{tmp_path/'t.db'}")
    monkeypatch.setenv("POLARNAV_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("POLARNAV_WEATHERAPI_KEY", raising=False)
    from polarnav import config, db
    config.get_settings.cache_clear()
    db.reset_engine()
    yield tmp_path
    db.reset_engine()
    config.get_settings.cache_clear()
