"""One entry point for every scrape: process lock, and at most one automatic re-login."""

import fcntl
import json
import shutil

from cegep_mcp.adapters.local.storage import SQLiteIndex, now
from cegep_mcp.config import Config
from cegep_mcp.scraper.engine import Scraper
from cegep_mcp.scraper.login import authenticate


async def _attempt(config: Config, scope: str) -> dict:
    first = Scraper(config)
    try:
        return await first.run(scope)
    except RuntimeError:
        if not first.guard.needs_login or config.login_mode != "stored-credentials":
            raise
    await authenticate(config)
    return await Scraper(config).run(scope)


def log_run(config: Config, scope: str, outcome: str, result: dict) -> None:
    """One line per run (no private data) for the reliability trial."""
    folder = config.root / "logs"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = {
        "at": now(),
        "scope": scope,
        "outcome": outcome,
        "errors": len(result.get("errors", [])),
        "verified": (result.get("reconciliation") or {}).get("verified"),
    }
    with (folder / "runs.jsonl").open("a") as handle:
        handle.write(json.dumps(line) + "\n")


def record_health(config: Config, ok: bool) -> dict:
    """Three failures in a row mark the scraper broken; scheduled runs then stop until a
    manual run succeeds. An expired session is not a failure of the scraper."""
    index = SQLiteIndex(config.root / "index.sqlite3")
    try:
        current = index.get("status", "health")
    except ValueError:
        current = {"consecutive_failures": 0}
    needs_login = index.get("status", "scrape").get("state") == "needs_login" if not ok else False
    failures = 0 if ok else current["consecutive_failures"] + (0 if needs_login else 1)
    health = {
        "consecutive_failures": failures,
        "scraper_broken": failures >= 3,
        "last_ok": now() if ok else current.get("last_ok"),
    }
    index.upsert("status", "health", health)
    return health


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
            result = await _attempt(config, scope)
            record_health(config, ok=True)
            log_run(config, scope, result.get("state", "ok"), result)
            return result
        except Exception:
            record_health(config, ok=False)
            log_run(config, scope, "failed", {})
            raise
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
