"""Sequential local schedule with quiet hours and a process-wide scrape lock."""

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from cegep_mcp.config import Config
from cegep_mcp.scraper.runner import run_scrape


async def scheduled_scrape(config: Config):
    current = datetime.now(ZoneInfo(config.timezone))
    minute = current.hour * 60 + current.minute
    if 90 < minute < 300:
        return
    await run_scrape(config, "all")


async def run_scheduler(config: Config):
    scheduler = AsyncIOScheduler(timezone=config.timezone)
    scheduler.add_job(
        scheduled_scrape,
        "interval",
        hours=config.interval_hours,
        jitter=900,
        args=[config],
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    try:
        await asyncio.Event().wait()
    finally:
        scheduler.shutdown(wait=False)
