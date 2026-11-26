"""Sequential local schedule with quiet hours and a process-wide scrape lock."""

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.config import Config
from cegep_mcp.scraper.runner import run_scrape
from cegep_mcp.secrets import has_credentials


async def scheduled_scrape(config: Config):
    current = datetime.now(ZoneInfo(config.timezone))
    minute = current.hour * 60 + current.minute
    if 90 < minute < 300:
        return
    index = SQLiteIndex(config.root / "index.sqlite3")
    if (
        config.login_mode == "stored-credentials"
        and not (config.root / "session/storage_state.json").exists()
        and not has_credentials()
    ):
        return  # setup is not finished yet (no login stored): not a failure of the scraper
    try:
        if index.get("status", "health").get("scraper_broken"):
            return  # three failures in a row: stop until a manual refresh succeeds
    except ValueError:
        pass
    try:
        await run_scrape(config, "all")
    except Exception:
        pass  # recorded in status; the next interval tries again unless broken


async def run_scheduler(config: Config):
    scheduler = AsyncIOScheduler(timezone=config.timezone)
    scheduler.add_job(
        scheduled_scrape,
        "interval",
        next_run_time=datetime.now(ZoneInfo(config.timezone)) + timedelta(seconds=30),
        hours=config.interval_hours,
        jitter=config.jitter_minutes * 60,  # a random delay of 0 up to this, every run
        args=[config],
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    try:
        await asyncio.Event().wait()
    finally:
        scheduler.shutdown(wait=False)
