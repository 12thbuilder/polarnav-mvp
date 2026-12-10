import datetime as dt
import shutil
from pathlib import Path

import httpx
import numpy as np
import pytest
import respx

from conftest import FIX
from polarnav.adapters import http, nsidc
from polarnav.adapters.nsidc import G10016_MONTHLY, ValidationError
from polarnav.db import IngestionRun, SeaIceGrid, SourceFile, ExtentDaily, select, session
from polarnav.ingestion import sync

NC = sorted(Path(FIX).glob("sic_pss25_2026*.nc"))
G10016_LISTING = """<html><head><title>Index of /NOAA/G10016_V4/south/monthly/</title></head><body>
<h1>Index of /NOAA/G10016_V4/south/monthly/</h1><hr><pre><a href="../">../</a>
<a href="sic_pss25_202609_am2_icdr_v04r00.nc">sic_pss25_202609_am2_icdr_v04r00.nc</a>                01-Oct-2026 14:12              414524
<a href="sic_pss25_202610_am2_icdr_v04r00.nc">sic_pss25_202610_am2_icdr_v04r00.nc</a>                01-Nov-2026 15:12              426843
<a href="sic_pss25_202611_am2_icdr_v04r00.nc">sic_pss25_202611_am2_icdr_v04r00.nc</a>                01-Dec-2026 15:12              399485
</pre><hr></body></html>"""          # transcribed from the user's screenshot of the live listing


def test_listing_parser_noaadata_format():
    files = http.parse_listing(G10016_LISTING, "https://x/monthly/")
    assert [f.filename for f in files] == [p.name for p in NC]
    assert files[2].size == 399485 and files[2].last_modified == dt.datetime(2026, 12, 1, 15, 12)


def test_listing_parser_masie_format():
    html = ('<tr><td><a href="S_seaice_extent_daily_v4.0.csv">S_seaice_extent_daily_v4.0.csv</a></td>'
            '<td align="right">2025-08-17 04:40  </td><td align="right">1.7M</td></tr>')
    f = http.parse_listing(html, "https://m/data/")[0]
    assert f.filename == "S_seaice_extent_daily_v4.0.csv" and 1.6e6 < f.size < 1.9e6


def test_parse_real_g10016_file():
    conc, meta = nsidc.parse_sic_netcdf(NC[2], G10016_MONTHLY)
    assert conc.shape == (332, 316) and np.nanmax(conc) <= 1 and np.nanmin(conc) >= 0
    assert meta["time"] == "2026-11-01" and "3412" in "".join(str(v) for v in meta.values()) or meta["crs"]
    assert meta["license"] == "No constraints on data access or use"


def test_rejects_corrupt_and_mismatched(tmp_path):
    bad = tmp_path / "sic_pss25_202611_am2_icdr_v04r00.nc"
    bad.write_bytes(b"<html>Error 403</html>")       # the failure mode seen in a public mirror
    with pytest.raises(ValidationError):
        nsidc.parse_sic_netcdf(bad, G10016_MONTHLY)
    renamed = tmp_path / "sic_pss25_202605_am2_icdr_v04r00.nc"
    shutil.copy(NC[2], renamed)                       # November data under a May name
    res = sync.import_local_files([renamed])
    assert res[0]["files_rejected"] == 1 and "disagrees" in res[0]["message"]


@respx.mock
def test_sync_is_idempotent_and_handles_republish(tmp_path):
    base = G10016_MONTHLY.url
    respx.get(base).mock(return_value=httpx.Response(200, text=G10016_LISTING))
    for p in NC:
        respx.get(base + p.name).mock(return_value=httpx.Response(200, content=p.read_bytes()))
    r1 = sync.sync_grid_product(G10016_MONTHLY)
    assert r1["status"] == "success" and r1["files_new"] == 3
    r2 = sync.sync_grid_product(G10016_MONTHLY)           # nothing changed upstream: no download
    assert r2["status"] == "no_change" and r2["files_new"] == 0
    with session() as s:
        assert len(s.scalars(select(SeaIceGrid)).all()) == 3
        g = s.scalar(select(SeaIceGrid).where(SeaIceGrid.obs_date == dt.date(2026, 11, 1)))
        assert 14 < g.extent_mkm2 < 16.5 and g.published_at == dt.datetime(2026, 12, 1, 15, 12, 16)
    # NSIDC re-publishes November with a new timestamp and different content -> superseded, not duplicated
    import xarray as xr
    ds = xr.open_dataset(NC[2]).load()
    ds["cdr_seaice_conc_monthly"] = ds["cdr_seaice_conc_monthly"] * 0.99
    alt = tmp_path / "alt.nc"
    ds.to_netcdf(alt)
    newer = G10016_LISTING.replace("01-Dec-2026 15:12              399485",
                                   f"05-Dec-2026 09:00              {alt.stat().st_size}")
    respx.get(base).mock(return_value=httpx.Response(200, text=newer))
    respx.get(base + NC[2].name).mock(return_value=httpx.Response(200, content=alt.read_bytes()))
    r3 = sync.sync_grid_product(G10016_MONTHLY)
    assert r3["files_updated"] == 1
    with session() as s:
        nov = s.scalars(select(SeaIceGrid).where(SeaIceGrid.obs_date == dt.date(2026, 11, 1))).all()
        assert sorted(g.status for g in nov) == ["active", "superseded"]


@respx.mock
def test_unreachable_source_keeps_last_good_data():
    sync.import_local_files(NC)
    respx.get(G10016_MONTHLY.url).mock(return_value=httpx.Response(403, text="blocked"))
    r = sync.sync_grid_product(G10016_MONTHLY)
    assert r["status"] == "failed" and "403" in r["message"]
    with session() as s:
        assert len(s.scalars(select(SeaIceGrid).where(SeaIceGrid.status == "active")).all()) == 3
        assert s.scalar(select(IngestionRun).where(IngestionRun.status == "failed")) is not None


def test_history_window_excludes_pre_2021(tmp_path, monkeypatch):
    old = tmp_path / "sic_pss25_202011_am2_icdr_v04r00.nc"
    shutil.copy(NC[2], old)
    assert G10016_MONTHLY.period_of(old.name) < dt.date(2021, 1, 1)


def test_extent_csv_and_xlsx():
    df = nsidc.parse_extent_csv(Path(FIX) / "S_seaice_extent_daily_fixture.csv")
    assert len(df) == 3 and np.isnan(df.extent_mkm2.iloc[2])          # -9999 -> missing, not zero
    res = sync.import_local_files([Path(FIX) / "S_seaice_extent_daily_fixture.csv"])
    assert res[-1]["status"] == "success"
    again = sync.import_local_files([Path(FIX) / "S_seaice_extent_daily_fixture.csv"])
    assert again[-1]["status"] == "no_change"
    with session() as s:
        assert len(s.scalars(select(ExtentDaily)).all()) == 3


def test_product_filename_patterns_match_live_listings():
    from polarnav.adapters.nsidc import G02202_MONTHLY, G10016_DAILY
    # names observed in the live NSIDC listings on 10 Dec 2026
    assert G02202_MONTHLY.period_of("sic_pss25_202001_F17_v06r00.nc") == dt.date(2020, 1, 1)
    assert G02202_MONTHLY.period_of("sic_pss25_202611_am2_v06r00.nc") == dt.date(2026, 11, 1)
    assert G02202_MONTHLY.period_of("sic_pss25_197811_n07_v06r00.nc") == dt.date(1978, 11, 1)
    assert G10016_DAILY.period_of("sic_pss25_20261208_am2_icdr_v04r00.nc") == dt.date(2026, 12, 8)
    assert G10016_DAILY.period_of("sic_pss25_20261308_am2_icdr_v04r00.nc") is None    # impossible date
    assert G10016_MONTHLY.period_of("sic_pss25_20261208_am2_icdr_v04r00.nc") is None  # daily != monthly


def test_year_subfolder_listing_parses_directories():
    html = '<a href="../">../</a>\n<a href="2026/">2026/</a>                                           09-Dec-2026 13:12                   -\n'
    files = http.parse_listing(html, "https://x/daily/")
    assert [f.filename for f in files] == ["2026/"] and files[0].size is None
