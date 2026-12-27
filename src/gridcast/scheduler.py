"""Runs the daily refresh shortly after the issue time, and again every hour until it succeeds."""

from datetime import datetime, timedelta

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from gridcast import service
from gridcast.settings import Settings, get_settings
from gridcast.zones import ZONES

log = structlog.get_logger()

RUN_HOUR, RUN_MINUTE = 10, 5
LAST_HOUR = 22
MISFIRE_SECONDS = 1800


def daily_job() -> None:
    """Refresh when tomorrow has no forecast; a failure is logged and the next hour tries again."""
    settings = get_settings()
    if not missed_today(settings, datetime.now(ZONES["peninsula"].tz)):
        return
    try:
        service.refresh(settings, service.current_scope(settings, service.today_in_spain()))
    except Exception:
        log.exception("refresh_failed")


def missed_today(settings: Settings, now: datetime) -> bool:
    """Tell whether the time of the run has passed and tomorrow still has no forecast.

    That is so at 10:05, after a failure, and when the computer was off at that time.
    """
    newest = service.newest_published_day(settings)
    due = (now.hour, now.minute) >= (RUN_HOUR, RUN_MINUTE)
    return due and (newest is None or newest < now.date() + timedelta(days=1))


def build_scheduler() -> BlockingScheduler:
    """Return a scheduler with the daily job from 10:05 Madrid time."""
    scheduler = BlockingScheduler(timezone="Europe/Madrid")
    scheduler.add_job(
        daily_job,
        CronTrigger(hour=f"{RUN_HOUR}-{LAST_HOUR}", minute=RUN_MINUTE, timezone="Europe/Madrid"),
        id="daily-refresh",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_SECONDS,
    )
    return scheduler


def run_forever() -> None:
    """Catch up on a missed run, then start the scheduler and block."""
    daily_job()
    log.info("scheduler_started", hour=RUN_HOUR, minute=RUN_MINUTE)
    build_scheduler().start()
