"""Idempotent NSIDC ingestion.

For each gridded product:
  1. list the official HTTPS folder
  2. keep files inside the history window (2021-01 onward)
  3. skip files already held with the same name + listing timestamp/size (no download)
  4. download new/changed files (retry + resume), validate, parse
  5. store: SourceFile (+sha256), SeaIceGrid (original values kept in a .npy array)
  6. a re-published file with a new checksum supersedes the old grid (history kept)
Every run writes an IngestionRun row. A failed run never deletes or replaces existing data,
so the last successful dataset stays available.
"""
from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import numpy as np

from ..adapters import http, nsidc
from ..adapters.nsidc import EXTENT_PRODUCT, GRID_PRODUCTS, GridProduct, ValidationError
from ..config import get_settings
from ..db import ExtentDaily, IngestionRun, SeaIceGrid, SourceFile, select, session, utcnow
from ..grid import extent_and_area
from ..logging import log


def _window_start() -> dt.date:
    return dt.date.fromisoformat(get_settings().history_start)


def _store_dir(*parts) -> Path:
    p = get_settings().data_dir.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _start_run(product: str, trigger: str) -> int:
    with session() as s:
        r = IngestionRun(product=product, trigger=trigger)
        s.add(r)
        s.flush()
        return r.id


def _finish_run(run_id: int, **kw) -> dict:
    with session() as s:
        r = s.get(IngestionRun, run_id)
        for k, v in kw.items():
            setattr(r, k, v)
        r.finished_at = utcnow()
        out = {c.name: getattr(r, c.name) for c in r.__table__.columns}
    log.info("ingestion_run", **{k: str(v) for k, v in out.items()})
    return out


def _register_grid_file(product: GridProduct, path: Path, filename: str, url: str, origin: str,
                        remote_last_modified=None, remote_size=None) -> str:
    """Validate + store one file. Returns 'new' | 'updated' | 'unchanged'. Raises ValidationError."""
    period = product.period_of(filename)
    if period is None:
        raise ValidationError(f"file name {filename!r} does not match {product.filename_re.pattern}")
    digest = http.sha256(path)
    with session() as s:
        same = s.scalar(select(SourceFile).where(SourceFile.product == product.key,
                                                 SourceFile.filename == filename,
                                                 SourceFile.sha256 == digest))
        if same:
            return "unchanged"
    conc, meta = nsidc.parse_sic_netcdf(path, product)       # raises ValidationError
    n = 10 if product.temporal == "daily" else 7
    if meta.get("time") and meta["time"][:n] != period.isoformat()[:n]:
        raise ValidationError(f"file time {meta['time']} disagrees with name period {period}")
    keep = _store_dir("raw", product.key) / filename
    if path.resolve() != keep.resolve():
        shutil.copy2(path, keep)
    arr_path = _store_dir("grids", product.key) / f"{period:%Y%m%d}_{digest[:12]}.npy"
    np.save(arr_path, conc)
    ext, area = extent_and_area(conc)
    published = None
    if meta.get("date_created"):
        published = dt.datetime.fromisoformat(meta["date_created"].replace("Z", "+00:00")).replace(tzinfo=None)
    with session() as s:
        prev = s.scalars(select(SeaIceGrid).where(SeaIceGrid.product == product.key,
                                                  SeaIceGrid.obs_date == period,
                                                  SeaIceGrid.status == "active")).all()
        for g in prev:
            g.status = "superseded"
            s.get(SourceFile, g.source_file_id).status = "superseded"
        sf = SourceFile(product=product.key, filename=filename, url=url, origin=origin,
                        remote_last_modified=remote_last_modified, remote_size=remote_size,
                        size=keep.stat().st_size, sha256=digest, local_path=str(keep))
        s.add(sf)
        s.flush()
        s.add(SeaIceGrid(product=product.key, dataset_id=product.dataset_id, version=product.version,
                         variable=product.variable, temporal=product.temporal, obs_date=period,
                         source_file_id=sf.id, published_at=published or remote_last_modified,
                         extent_mkm2=ext, area_mkm2=area, array_path=str(arr_path), attrs=meta))
    return "updated" if prev else "new"


def sync_grid_product(product: GridProduct, trigger: str = "manual") -> dict:
    run = _start_run(product.key, trigger)
    try:
        listing = http.list_directory(product.url)
        if product.year_subfolders:
            years = [f for f in listing if f.filename.rstrip("/").isdigit()
                     and int(f.filename.rstrip("/")) >= _window_start().year]
            listing = [x for y in years for x in http.list_directory(product.url.rstrip("/") + "/" + y.filename)]
    except http.SourceUnavailable as e:
        return _finish_run(run, status="failed", message=str(e))
    start = _window_start()
    if product.temporal == "daily":
        start = max(start, dt.date.today() - dt.timedelta(days=get_settings().daily_grid_days))
    wanted = [f for f in listing if (p := product.period_of(f.filename)) and p >= start]
    new = upd = rej = 0
    errors = []
    with session() as s:
        held = {(f.filename, f.remote_last_modified, f.remote_size) for f in
                s.scalars(select(SourceFile).where(SourceFile.product == product.key,
                                                   SourceFile.status == "active"))}
    for f in wanted:
        if (f.filename, f.last_modified, f.size) in held:
            continue                                           # nothing changed upstream
        tmp = _store_dir("tmp") / f.filename
        try:
            http.download(f.url, tmp, f.size)
            res = _register_grid_file(product, tmp, f.filename, f.url, "nsidc_https", f.last_modified, f.size)
            new += res == "new"
            upd += res == "updated"
        except (http.SourceUnavailable, ValidationError) as e:
            rej += 1
            errors.append(f"{f.filename}: {e}")
        finally:
            tmp.unlink(missing_ok=True)
    status = "failed" if rej and not (new or upd) and rej == len(wanted) else \
        "partial" if rej else "success" if (new or upd) else "no_change"
    return _finish_run(run, status=status, files_listed=len(wanted), files_new=new, files_updated=upd,
                       files_rejected=rej, latest_obs_date=_latest(product.key),
                       message="; ".join(errors)[:4000] or None)


def import_local_files(paths: list[Path]) -> list[dict]:
    """Register files obtained from NSIDC by other means (e.g. downloaded by a user). They go through
    exactly the same validation; provenance is recorded as origin='local_import'."""
    results = []
    for product in GRID_PRODUCTS.values():
        mine = [p for p in paths if product.period_of(p.name)]
        if not mine:
            continue
        run = _start_run(product.key, "local")
        new = upd = rej = 0
        errors = []
        for p in mine:
            try:
                r = _register_grid_file(product, p, p.name, f"local-import:{p.name}", "local_import")
                new += r == "new"
                upd += r == "updated"
            except ValidationError as e:
                rej += 1
                errors.append(f"{p.name}: {e}")
        results.append(_finish_run(run, status="partial" if rej else ("success" if new or upd else "no_change"),
                                   files_listed=len(mine), files_new=new, files_updated=upd,
                                   files_rejected=rej, latest_obs_date=_latest(product.key),
                                   message="; ".join(errors) or None))
    ext = [p for p in paths if p.suffix.lower() in (".csv", ".xlsx") and "xtent" in p.name]
    for p in ext:
        results.append(_ingest_extent_file(p, f"local-import:{p.name}", "local_import", "local"))
    return results


def _ingest_extent_file(path: Path, url: str, origin: str, trigger: str, remote_last_modified=None) -> dict:
    key = EXTENT_PRODUCT["key"]
    run = _start_run(key, trigger)
    try:
        df = nsidc.parse_extent_xlsx(path) if path.suffix.lower() == ".xlsx" else nsidc.parse_extent_csv(path)
    except (ValidationError, ValueError, KeyError) as e:
        return _finish_run(run, status="failed", files_listed=1, files_rejected=1, message=f"{path.name}: {e}")
    df = df[df.obs_date >= _window_start()]
    digest = http.sha256(path)
    with session() as s:
        if s.scalar(select(SourceFile).where(SourceFile.product == key, SourceFile.sha256 == digest)):
            pass_through = True
        else:
            pass_through = False
    if pass_through:
        return _finish_run(run, status="no_change", files_listed=1, latest_obs_date=_latest_extent())
    keep = _store_dir("raw", key) / path.name
    if path.resolve() != keep.resolve():
        shutil.copy2(path, keep)
    added = changed = 0
    with session() as s:
        sf = SourceFile(product=key, filename=path.name, url=url, origin=origin, size=keep.stat().st_size,
                        sha256=digest, local_path=str(keep), remote_last_modified=remote_last_modified)
        s.add(sf)
        s.flush()
        have = {r.obs_date: r for r in s.scalars(select(ExtentDaily).where(ExtentDaily.product == key))}
        for row in df.itertuples(index=False):
            val = None if np.isnan(row.extent_mkm2) else float(row.extent_mkm2)
            miss = None if row.missing_mkm2 is None or np.isnan(row.missing_mkm2) else float(row.missing_mkm2)
            cur = have.get(row.obs_date)
            if cur is None:
                s.add(ExtentDaily(product=key, obs_date=row.obs_date, extent_mkm2=val, missing_mkm2=miss,
                                  source_file_id=sf.id))
                added += 1
            elif cur.extent_mkm2 != val:              # NSIDC revised a value: apply it, keep provenance
                cur.extent_mkm2, cur.missing_mkm2, cur.source_file_id = val, miss, sf.id
                changed += 1
    return _finish_run(run, status="success" if added or changed else "no_change", files_listed=1,
                       files_new=int(added > 0), files_updated=int(changed > 0),
                       latest_obs_date=_latest_extent(), message=f"{added} new days, {changed} revised")


def sync_extent(trigger: str = "manual") -> dict:
    url = get_settings().nsidc_g02135_daily_csv_url
    tmp = _store_dir("tmp") / url.rsplit("/", 1)[-1]
    try:
        http.download(url, tmp)
    except http.SourceUnavailable as e:
        run = _start_run(EXTENT_PRODUCT["key"], trigger)
        return _finish_run(run, status="failed", message=str(e))
    try:
        return _ingest_extent_file(tmp, url, "nsidc_https", trigger)
    finally:
        tmp.unlink(missing_ok=True)


def sync_all(trigger: str = "manual") -> list[dict]:
    out = [sync_grid_product(p, trigger) for p in GRID_PRODUCTS.values()]
    out.append(sync_extent(trigger))
    return out


def _latest(product_key: str) -> dt.date | None:
    with session() as s:
        return s.scalar(select(SeaIceGrid.obs_date).where(SeaIceGrid.product == product_key,
                                                          SeaIceGrid.status == "active")
                        .order_by(SeaIceGrid.obs_date.desc()).limit(1))


def _latest_extent() -> dt.date | None:
    with session() as s:
        return s.scalar(select(ExtentDaily.obs_date).where(ExtentDaily.extent_mkm2.is_not(None))
                        .order_by(ExtentDaily.obs_date.desc()).limit(1))
