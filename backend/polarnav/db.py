"""Database models (SQLAlchemy 2). SQLite by default for a zero-setup prototype; the models use
only portable types so POLARNAV_DATABASE_URL can point at PostgreSQL/PostGIS unchanged."""
from __future__ import annotations

import datetime as dt
from contextlib import contextmanager

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine, select)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import get_settings


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class SourceFile(Base):
    """One retrieved file, exactly as published by NSIDC (or supplied manually)."""
    __tablename__ = "source_file"
    __table_args__ = (UniqueConstraint("product", "filename", "sha256"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(32))          # nsidc_https | local_import
    remote_last_modified: Mapped[dt.datetime | None] = mapped_column(DateTime)
    remote_size: Mapped[int | None] = mapped_column(Integer)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    local_path: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(16), default="active")   # active | superseded | invalid
    error: Mapped[str | None] = mapped_column(Text)


class SeaIceGrid(Base):
    """A processed concentration grid. Original values preserved (fraction 0-1, NaN = land/no data)."""
    __tablename__ = "seaice_grid"
    id: Mapped[int] = mapped_column(primary_key=True)
    product: Mapped[str] = mapped_column(String(64), index=True)
    dataset_id: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(16))
    variable: Mapped[str] = mapped_column(String(64))
    temporal: Mapped[str] = mapped_column(String(16))          # monthly | daily
    obs_date: Mapped[dt.date] = mapped_column(Date, index=True)  # first day of the period
    crs: Mapped[str] = mapped_column(String(32), default="EPSG:3412")
    source_file_id: Mapped[int] = mapped_column(ForeignKey("source_file.id"))
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    processed_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    extent_mkm2: Mapped[float] = mapped_column(Float)          # cells >= 15 %
    area_mkm2: Mapped[float] = mapped_column(Float)            # sum(conc * cell area)
    array_path: Mapped[str] = mapped_column(Text)
    attrs: Mapped[dict] = mapped_column(JSON, default=dict)    # selected original netCDF metadata
    status: Mapped[str] = mapped_column(String(16), default="active")


class ExtentDaily(Base):
    __tablename__ = "extent_daily"
    __table_args__ = (UniqueConstraint("product", "obs_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product: Mapped[str] = mapped_column(String(64))
    obs_date: Mapped[dt.date] = mapped_column(Date, index=True)
    extent_mkm2: Mapped[float | None] = mapped_column(Float)
    missing_mkm2: Mapped[float | None] = mapped_column(Float)
    source_file_id: Mapped[int] = mapped_column(ForeignKey("source_file.id"))


class IngestionRun(Base):
    __tablename__ = "ingestion_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    product: Mapped[str] = mapped_column(String(64), index=True)
    trigger: Mapped[str] = mapped_column(String(16))           # schedule | manual | backfill | local
    started_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="running")  # success | no_change | partial | failed
    files_listed: Mapped[int] = mapped_column(Integer, default=0)
    files_new: Mapped[int] = mapped_column(Integer, default=0)
    files_updated: Mapped[int] = mapped_column(Integer, default=0)
    files_rejected: Mapped[int] = mapped_column(Integer, default=0)
    latest_obs_date: Mapped[dt.date | None] = mapped_column(Date)
    message: Mapped[str | None] = mapped_column(Text)


class WeatherCache(Base):
    __tablename__ = "weather_cache"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    payload: Mapped[dict] = mapped_column(JSON)


_engine = None
_Session = None


def engine():
    global _engine, _Session
    if _engine is None:
        url = get_settings().database_url
        _engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
        Base.metadata.create_all(_engine)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def reset_engine():
    global _engine, _Session
    if _engine is not None:
        _engine.dispose()
    _engine = _Session = None


@contextmanager
def session():
    engine()
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


__all__ = ["Base", "SourceFile", "SeaIceGrid", "ExtentDaily", "IngestionRun", "WeatherCache",
           "session", "engine", "reset_engine", "select", "utcnow", "Boolean"]
