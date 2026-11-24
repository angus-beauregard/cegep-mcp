"""One entry point for every scrape: process lock, and at most one automatic re-login."""

import fcntl
import shutil

from cegep_mcp.config import Config
from cegep_mcp.scraper.engine import Scraper
from cegep_mcp.scraper.login import authenticate


async def run_scrape(config: Config, scope: str = "all") -> dict:
    """Run a scrape; if the session expired and stored credentials are enabled, log in
    once and retry once. A second failure is raised, never retried in a loop."""
    free = shutil.disk_usage(config.root).free
    if free < config.min_free_bytes:
        return {"state": "low_disk", "free_bytes": free}
    with (config.root / "scrape.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"state": "already_running"}
        try:
            first = Scraper(config)
            try:
                return await first.run(scope)
            except RuntimeError:
                if not first.guard.needs_login or config.login_mode != "stored-credentials":
                    raise
            await authenticate(config)
            return await Scraper(config).run(scope)
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
