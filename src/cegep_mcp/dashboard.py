"""Local web dashboard: status, reconciliation and settings. Localhost only, token-protected.

It never shows credentials, message text or grades; it can change validated settings and
start a refresh. The MCP tools cannot reach it, so an agent cannot change its own settings."""

import asyncio
import hmac
import secrets
import shutil
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from cegep_mcp import settings, study
from cegep_mcp.adapters.local.storage import KINDS, SQLiteIndex
from cegep_mcp.config import Config

PAGE = (Path(__file__).parent / "dashboard.html").read_text()
WARN_BYTES = 4 * 1024**3


def token_for(root: Path) -> str:
    path = root / "dashboard-token"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32))
        path.chmod(0o600)
    return path.read_text().strip()


def snapshot(config: Config) -> dict:
    index = SQLiteIndex(config.root / "index.sqlite3")
    counts = {}
    for kind in sorted(KINDS - {"status", "portal_counts", "drafts"}):
        everything = index.list(kind, include_removed=True)
        removed = sum(1 for r in everything if r.get("record_state") == "removed")
        counts[kind] = {"active": len(everything) - removed, "removed": removed}
    states = {r["id"]: r for r in index.list("status")}
    reconciliation = states.get("reconciliation", {})
    session = config.root / "session/storage_state.json"
    used = sum(p.stat().st_size for p in config.root.rglob("*") if p.is_file())
    free = shutil.disk_usage(config.root).free
    try:
        from cegep_mcp.secrets import credentials

        credentials()
        has_credentials = True
    except Exception:
        has_credentials = False
    scrape = states.get("scrape", {})
    study_items = study.listings(index)
    courses = {
        row["id"]: row.get("code") or row["id"]
        for row in index.list("courses", include_removed=True)
    }
    for row in study_items:
        row["course"] = courses.get(row["course"], row["course"])
    study_counts = Counter((row["course"], row["lane"]) for row in study_items)
    return {
        "scrape": {
            k: scrape.get(k) for k in ("state", "last_scrape", "last_attempt", "error", "requests")
        },
        "errors": scrape.get("errors", [])[:10],
        "reconciliation": {
            k: reconciliation.get(k) for k in ("verified", "complete", "checked", "checked_at")
        }
        | {
            "problems": reconciliation.get("problems", []),
            "unverifiable": reconciliation.get("unverifiable", []),
        },
        "counts": counts,
        "study": {
            "counts": [
                {"course": course, "lane": lane, "count": count}
                for (course, lane), count in sorted(study_counts.items())
            ],
            "newest": [
                {key: row[key] for key in ("course", "lane", "title", "created_at")}
                for row in study_items[:8]
            ],
        },
        "storage": {
            "used_bytes": used,
            "warn": used >= WARN_BYTES,
            "free_bytes": free,
            "low_disk": free < config.min_free_bytes,
        },
        "checklist": {
            "credentials_in_keychain": has_credentials,
            "session_saved": session.exists(),
            "session_age_minutes": round((time.time() - session.stat().st_mtime) / 60)
            if session.exists()
            else None,
            "has_scraped": bool(scrape.get("last_scrape")),
        },
        "settings": settings.describe(config),
        "pending_sends": pending_sends(index),
        "last_changes": index.changes_after(max(0, _last_seq(index) - 8))[-8:],
    }


def pending_sends(index: SQLiteIndex) -> list[dict]:
    """Drafts waiting for the student's Approve/Deny, with the exact text that would be sent."""
    from cegep_mcp import sending

    waiting = []
    for approval in index.list("send_approvals", state="pending"):
        try:
            draft = index.get("drafts", approval["draft_id"])
        except ValueError:
            continue
        if sending.fingerprint(draft) != approval["fingerprint"]:
            continue  # edited since: the old request is void
        waiting.append(
            {
                "draft_id": approval["draft_id"],
                "fingerprint": approval["fingerprint"],
                "to": draft["to"],
                "subject": draft["subject"],
                "body": draft["body"],
                "requested_at": approval["requested_at"],
            }
        )
    return waiting


def _last_seq(index: SQLiteIndex) -> int:
    row = index.db.execute("SELECT COALESCE(MAX(seq),0) AS s FROM change_events").fetchone()
    return int(row["s"])


def create_dashboard(
    config: Config, port: int = 8766, extra_hosts: list[str] | None = None
) -> Starlette:
    token = token_for(config.root)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    hosts |= {f"{h}:{port}" for h in extra_hosts or []}
    running: dict[str, asyncio.Task] = {}

    def guard(request: Request) -> Response | None:
        if request.headers.get("host") not in hosts:
            return Response("Forbidden host", status_code=403)  # DNS-rebinding defence
        cookie = request.cookies.get("dashboard", "")
        if not hmac.compare_digest(cookie.encode(), token.encode()):
            return Response("Open the link printed by `cegep-mcp dashboard`.", status_code=401)
        if request.method == "POST":
            origin = request.headers.get("origin", "")
            if origin != f"http://{request.headers.get('host')}":
                return Response("Forbidden origin", status_code=403)
        return None

    async def page(request: Request) -> Response:
        supplied = request.query_params.get("token")
        if supplied is not None:
            if request.headers.get("host") not in hosts or not hmac.compare_digest(
                supplied.encode(), token.encode()
            ):
                return Response("Invalid token", status_code=401)
            reply = RedirectResponse(
                "/",
                status_code=303,
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
            )
            reply.set_cookie("dashboard", token, httponly=True, samesite="strict", path="/")
            return reply
        denied = guard(request)
        return denied or HTMLResponse(PAGE, headers={"Cache-Control": "no-store"})

    async def status(request: Request) -> Response:
        return guard(request) or JSONResponse(
            await asyncio.to_thread(snapshot, config), headers={"Cache-Control": "no-store"}
        )

    async def save_settings(request: Request) -> Response:
        denied = guard(request)
        if denied:
            return denied
        try:
            body = await request.json()
            saved = settings.save(config.root, body)
        except (ValueError, TypeError) as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        return JSONResponse({"saved": sorted(saved)})

    async def decide_send(request: Request) -> Response:
        denied = guard(request)
        if denied:
            return denied
        from cegep_mcp import sending

        try:
            body = await request.json()
            index = SQLiteIndex(config.root / "index.sqlite3")
            state = sending.decide(
                index,
                str(body["draft_id"]),
                str(body["fingerprint"]),
                body["decision"] == "approve",
                "dashboard",
            )
        except (ValueError, KeyError, TypeError, sending.SendRefused) as error:
            return JSONResponse({"error": str(error)}, status_code=400)
        return JSONResponse({"state": state})

    async def refresh(request: Request) -> Response:
        denied = guard(request)
        if denied:
            return denied
        if "job" in running and not running["job"].done():
            return JSONResponse({"state": "already_running"})
        from cegep_mcp.scraper.runner import run_scrape

        fresh = Config.load() if config.root == Config.load().root else replace(config)
        running["job"] = asyncio.create_task(run_scrape(fresh, "all"))
        running["job"].add_done_callback(lambda t: t.exception())
        return JSONResponse({"state": "started"})

    return Starlette(
        routes=[
            Route("/", page),
            Route("/api/status", status),
            Route("/api/settings", save_settings, methods=["POST"]),
            Route("/api/refresh", refresh, methods=["POST"]),
            Route("/api/send-decision", decide_send, methods=["POST"]),
        ]
    )
