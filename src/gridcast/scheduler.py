"""Runs the daily refresh shortly after the issue time, every day."""

from datetime import date, datetime, timedelta

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from gridcast import service
from gridcast.settings import Settings, get_settings
from gridcast.zones import ZONES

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


def missed_today(settings: Settings, now: datetime) -> bool:
    """Tell whether today's run is over and tomorrow still has no forecast.

    That happens when the computer was off at the time of the run.
    """
    newest = service.newest_published_day(settings)
    due = (now.hour, now.minute) >= (RUN_HOUR, RUN_MINUTE)
    return due and (newest is None or newest < now.date() + timedelta(days=1))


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
    """Catch up on a missed run, then start the scheduler and block."""
    if missed_today(get_settings(), datetime.now(ZONES["peninsula"].tz)):
        daily_job()
    log.info("scheduler_started", hour=RUN_HOUR, minute=RUN_MINUTE)
    build_scheduler().start()
