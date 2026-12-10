"""Data provenance and freshness. Labels follow the brief exactly; 'Live' is never produced
because no NSIDC product used here is a live feed."""
from __future__ import annotations

import datetime as dt

from ..adapters.nsidc import EXTENT_PRODUCT, GRID_PRODUCTS
from ..db import ExtentDaily, IngestionRun, SeaIceGrid, select, session

ICEBERG_STATUS = {
    "key": "ICEBERGS", "title": "Antarctic iceberg observations", "label": "Unavailable",
    "reason": ("NSIDC, the only ice-data provider allowed in PolarNav, does not publish current "
               "Antarctic iceberg observations. NSIDC-0350 (GPS on six Ross Sea giant icebergs) ends in "
               "2006, and G00874 (International Ice Patrol drift tracks) covers the North Atlantic. "
               "No other provider has been substituted."),
    "checked": ["NSIDC-0350 v1", "G00874 v1"],
}


def _month_iter(start: dt.date, end: dt.date):
    d = start.replace(day=1)
    while d <= end:
        yield d
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def _runs(s, key):
    runs = s.scalars(select(IngestionRun).where(IngestionRun.product == key)
                     .order_by(IngestionRun.started_at.desc()).limit(50)).all()
    last = runs[0] if runs else None
    ok = next((r for r in runs if r.status in ("success", "no_change", "partial")), None)
    return last, ok


def classify(latest: dt.date | None, period_days: int, lag_days: int, today: dt.date) -> str:
    """'Latest NSIDC data' while the next publication is not yet overdue; 'Stale' once it is."""
    if latest is None:
        return "Unavailable"
    period_end = latest + dt.timedelta(days=period_days - 1)
    overdue = period_end + dt.timedelta(days=period_days + lag_days + 7)
    return "Stale" if today > overdue else "Latest NSIDC data"


def status_report(today: dt.date | None = None) -> dict:
    from ..ingestion.scheduler import next_run_time
    today = today or dt.datetime.now(dt.timezone.utc).date()
    products = []
    with session() as s:
        for p in GRID_PRODUCTS.values():
            grids = s.scalars(select(SeaIceGrid).where(SeaIceGrid.product == p.key, SeaIceGrid.status == "active")
                              .order_by(SeaIceGrid.obs_date)).all()
            last, ok = _runs(s, p.key)
            latest = grids[-1].obs_date if grids else None
            products.append({
                "key": p.key, "dataset_id": p.dataset_id, "version": p.version, "title": p.title,
                "kind": p.kind, "temporal": p.temporal, "source_url": p.url, "url_verified": p.url_verified,
                "notes": p.notes, "observations": len(grids),
                "first_obs": grids[0].obs_date if grids else None, "latest_obs": latest,
                "latest_published": grids[-1].published_at if grids else None,
                "latest_retrieved": (s.get(SeaIceGrid, grids[-1].id).processed_at if grids else None),
                "label": classify(latest, 1 if p.temporal == "daily" else 31, p.publication_lag_days, today),
                "last_checked": last.finished_at if last else None,
                "last_check_status": last.status if last else "never",
                "last_check_message": last.message if last else None,
                "last_successful_ingestion": ok.finished_at if ok else None,
            })
        ext = s.scalars(select(ExtentDaily).where(ExtentDaily.extent_mkm2.is_not(None))
                        .order_by(ExtentDaily.obs_date)).all()
        last, ok = _runs(s, EXTENT_PRODUCT["key"])
        latest = ext[-1].obs_date if ext else None
        products.append({
            "key": EXTENT_PRODUCT["key"], "dataset_id": "G02135", "version": "4", "title": EXTENT_PRODUCT["title"],
            "kind": "near_real_time", "temporal": "daily", "url_verified": True, "observations": len(ext),
            "first_obs": ext[0].obs_date if ext else None, "latest_obs": latest,
            "label": classify(latest, 1, EXTENT_PRODUCT["publication_lag_days"], today),
            "last_checked": last.finished_at if last else None, "last_check_status": last.status if last else "never",
            "last_check_message": last.message if last else None,
            "last_successful_ingestion": ok.finished_at if ok else None, "notes": []})
        # merged monthly coverage across both gridded products, final CDR first
        merged = {}
        for p in sorted(GRID_PRODUCTS.values(), key=lambda q: q.precedence):
            if p.temporal != "monthly":
                continue
            for g in s.scalars(select(SeaIceGrid).where(SeaIceGrid.product == p.key, SeaIceGrid.status == "active")):
                merged[g.obs_date] = p.key
    start = dt.date(2021, 1, 1)
    end = max(merged) if merged else start
    months = list(_month_iter(start, end))
    gaps = [m for m in months if m not in merged]
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).replace(tzinfo=None), "today": today,
        "window": {"start": start, "requested_end": "latest 2026", "available_through": end if merged else None},
        "products": products, "icebergs": ICEBERG_STATUS,
        "monthly_coverage": {"months_in_window": len(months), "covered": len(months) - len(gaps),
                             "missing": [g.isoformat()[:7] for g in gaps]},
        "next_scheduled_check": next_run_time(),
        "live_feeds": [],
    }
