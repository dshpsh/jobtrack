from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.storage import Storage

logger = logging.getLogger(__name__)

CATCH_UP_THRESHOLD = timedelta(hours=20)
MISFIRE_GRACE_SECONDS = int(timedelta(hours=6).total_seconds())

DumpRunner = Callable[[str], Awaitable[None]]


def setup_scheduler(cron: str, dump_runner: DumpRunner) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    trigger = CronTrigger.from_crontab(cron)
    scheduler.add_job(
        dump_runner,
        trigger,
        args=["schedule"],
        id="daily_dump",
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        coalesce=True,
    )
    scheduler.start()
    return scheduler


async def catch_up_if_stale(storage: Storage, dump_runner: DumpRunner) -> bool:
    last_run = await storage.last_successful_dump_run_at()
    now = datetime.now(timezone.utc)
    if last_run is not None and last_run.tzinfo is None:
        last_run = last_run.replace(tzinfo=timezone.utc)
    if last_run is None or now - last_run > CATCH_UP_THRESHOLD:
        logger.info("Catch-up dump triggered (last successful run: %s)", last_run)
        await dump_runner("catchup")
        return True
    return False
