"""Runs the daily refresh shortly after the issue time, every day."""

from datetime import date

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from gridcast import service
from gridcast.settings import get_settings

log = structlog.get_logger()

RUN_HOUR, RUN_MINUTE = 10, 5
MISFIRE_SECONDS = 6 * 3600


def daily_job() -> None:
    """Refresh once; a failure is logged and the next run tries again."""
    settings = get_settings()
    try:
        service.refresh(settings, service.current_scope(settings, date.today()))
    except Exception:
        log.exception("refresh_failed")


def build_scheduler() -> BlockingScheduler:
    """Return a scheduler with the daily job at 10:05 Madrid time."""
    scheduler = BlockingScheduler(timezone="Europe/Madrid")
    scheduler.add_job(
        daily_job,
        CronTrigger(hour=RUN_HOUR, minute=RUN_MINUTE, timezone="Europe/Madrid"),
        id="daily-refresh",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_SECONDS,
    )
    return scheduler


def run_forever() -> None:
    """Start the scheduler and block."""
    log.info("scheduler_started", hour=RUN_HOUR, minute=RUN_MINUTE)
    build_scheduler().start()
