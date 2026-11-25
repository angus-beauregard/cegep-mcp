"""The doctor report: plain words, no private data (no names, grades or message text)."""

import json
import shutil
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.config import Config

PLIST = Path.home() / "Library/LaunchAgents/com.cegep-mcp.scrape.plist"
WARN_BYTES = 4 * 1024**3


def selectors_version() -> int:
    path = Path(__file__).parent / "selectors" / "jac.yaml"
    return int(yaml.safe_load(path.read_text()).get("version", 0))


def trial(config: Config) -> dict:
    """The 14-day reliability trial: full ('all') runs only, success = no failure and no errors."""
    path = config.root / "logs" / "runs.jsonl"
    runs = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                runs.append(json.loads(line))
            except ValueError:
                continue
    runs = [r for r in runs if r.get("scope") == "all"]
    if not runs:
        return {"runs": 0}
    started = datetime.fromisoformat(runs[0]["at"])
    days = (datetime.now(UTC) - started).total_seconds() / 86400
    good = sum(1 for r in runs if r["outcome"] == "ok")
    rate = good / len(runs)
    return {
        "runs": len(runs),
        "ok_runs": good,
        "success_rate": round(rate, 3),
        "days": round(days, 1),
        "started": runs[0]["at"],
        "passed": days >= 14 and rate >= 0.95,
    }


def report(config: Config) -> dict:
    index = SQLiteIndex(config.root / "index.sqlite3")
    states = {r["id"]: r for r in index.list("status")}
    scrape, health = states.get("scrape", {}), states.get("health", {})
    recon = states.get("reconciliation", {})
    session = config.root / "session/storage_state.json"
    used = sum(p.stat().st_size for p in config.root.rglob("*") if p.is_file())
    free = shutil.disk_usage(config.root).free
    documents = index.list("documents")
    unknown = sum(1 for d in documents if d.get("kind") == "unknown")
    counts = {
        kind: len(index.list(kind))
        for kind in (
            "courses", "documents", "evaluations", "grades", "calendar_events", "messages",
            "news_items", "outline_items",
        )
    }  # fmt: skip
    last = scrape.get("last_scrape")
    nxt = None
    if last:
        nxt = (datetime.fromisoformat(last) + timedelta(hours=config.interval_hours)).isoformat()
    lines = []
    if scrape.get("state") == "needs_login":
        lines.append("Login: the session expired. Run `cegep-mcp login`.")
    elif session.exists():
        age = round((time.time() - session.stat().st_mtime) / 60)
        lines.append(f"Login: a signed-in session is saved ({age} minutes old).")
    else:
        lines.append("Login: no saved session. Run `cegep-mcp login`.")
    lines.append(f"Last refresh: {last or 'never'} (state: {scrape.get('state', 'never run')}).")
    if scrape.get("error"):
        lines.append(f"Last error: {scrape['error']}.")  # layout errors name the page and field
    lines.append(
        f"Next scheduled refresh: {nxt or 'after the first refresh'} (every {config.interval_hours} h)."
    )
    if sys.platform == "darwin":
        lines.append(
            "Schedule installed: "
            + ("yes" if PLIST.exists() else "no (run `cegep-mcp schedule-install`).")
        )
    else:
        lines.append("Schedule: run by the scheduler service (`cegep-mcp schedule`).")
    if health.get("scraper_broken"):
        lines.append("Scraper: BROKEN after 3 failed runs in a row; scheduled runs are paused.")
    else:
        lines.append(
            f"Scraper: working ({health.get('consecutive_failures', 0)} failures in a row)."
        )
    if recon:
        verdict = (
            "complete"
            if recon.get("complete")
            else "verified with gaps"
            if recon.get("verified")
            else "MISMATCH"
        )
        lines.append(f"Completeness check: {verdict} ({recon.get('checked')} checks).")
        lines += [
            f"  problem: {p['course']} {p['kind']} {p['state']}" for p in recon.get("problems", [])
        ]
    run = trial(config)
    if run["runs"]:
        lines.append(
            f"Reliability trial: day {run['days']} of 14, {run['ok_runs']}/{run['runs']} full refreshes "
            f"clean ({run['success_rate']:.0%}; the goal is 95%)"
            + (" - PASSED." if run["passed"] else ".")
        )
    else:
        lines.append("Reliability trial: not started (no scheduled refresh has run yet).")
    lines.append("Data held: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()))
    lines.append(
        f"Unknown item types: {unknown}" + (" (kept as raw data, please report)" if unknown else "")
    )
    lines.append(
        f"Storage: {used / 1e6:.0f} MB of the {WARN_BYTES / 1e9:.0f} GB guard; {free / 1e9:.1f} GB disk free."
    )
    lines.append(
        f"Config: mark_as_read={config.mark_as_read}, search_depth={config.search_depth}, "
        f"login_mode={config.login_mode}, selectors v{selectors_version()}."
    )
    return {
        "ok": scrape.get("state") == "ok" and not health.get("scraper_broken"),
        "lines": lines,
        "scraper_broken": bool(health.get("scraper_broken")),
        "storage_warning": used >= WARN_BYTES,
        "low_disk": free < config.min_free_bytes,
        "unknown_item_types": unknown,
        "trial": run,
        "checked_at": datetime.now(UTC).isoformat(),
    }


def launchd_plist(executable: str, interval_hours: int) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.cegep-mcp.scrape</string>
<key>ProgramArguments</key><array><string>{executable}</string><string>scheduled-scrape</string></array>
<key>StartInterval</key><integer>{interval_hours * 3600}</integer>
<key>RunAtLoad</key><false/>
<key>StandardErrorPath</key><string>{Path.home()}/.cegep-mcp/logs/launchd.err</string>
</dict></plist>
"""
