"""Daily ingestion CHECK (not a claim that NSIDC publishes daily). Runs in-process with
APScheduler when POLARNAV_ENABLE_SCHEDULER=true; alternatively use cron with
`python -m polarnav sync`."""
from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from ..config import get_settings
from ..logging import log
from .sync import sync_all

_scheduler: BackgroundScheduler | None = None


def start() -> BackgroundScheduler:
    global _scheduler
    hh, mm = map(int, get_settings().daily_sync_utc.split(":"))
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(lambda: sync_all("schedule"), CronTrigger(hour=hh, minute=mm), id="nsidc_daily",
                       max_instances=1, coalesce=True, misfire_grace_time=3600)
    _scheduler.start()
    log.info("scheduler_started", daily_utc=get_settings().daily_sync_utc)
    return _scheduler


def next_run_time():
    if _scheduler is None:
        return None
    job = _scheduler.get_job("nsidc_daily")
    return job.next_run_time if job else None


def stop():
    if _scheduler:
        _scheduler.shutdown(wait=False)
