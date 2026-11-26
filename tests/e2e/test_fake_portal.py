"""Drive the real browser against synthetic responses, without live network."""

from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from cegep_mcp.scraper.guard import ReadOnlyGuard
from cegep_mcp.scraper.login import SELECTORS
from cegep_mcp.scraper.parsers import LayoutChanged, courses, evaluations, grades

ROOT = Path(__file__).parents[2] / "fixtures"


@pytest.mark.asyncio
async def test_browser_and_layout_mutation():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        context = await browser.new_context(service_workers="block")
        requested = []

        async def route(route):
            requested.append(route.request.url)
            await route.fulfill(
                status=200, content_type="text/html", body=(ROOT / "courses.html").read_text()
            )

        await context.route("**/*", route)
        page = await context.new_page()
        await page.goto("https://synthetic.omnivox.ca/cvir/doce/Default.aspx")
        records, targets = courses(await page.content(), SELECTORS["courses"], page.url)
        assert len(records) == 1
        assert set(targets[records[0]["id"]]) == {
            "documents",
            "grades",
            "evaluations",
            "calendar_events",
        }
        guard = ReadOnlyGuard({"synthetic.omnivox.ca"})
        for kind, url in targets[records[0]["id"]].items():
            if kind == "calendar_events":
                continue  # the calendar GET path is allowed by rule, not by exact approval
            assert not guard.permits(url, "GET", "document")
            guard.approve_read(url)
            assert guard.permits(url, "GET", "document")
        await page.locator(".card-panel-title").evaluate('(el)=>el.className="changed-title"')
        with pytest.raises(LayoutChanged, match="title or description"):
            courses(await page.content(), SELECTORS["courses"], page.url)
        assert len(requested) == 1
        await browser.close()


def test_changed_grade_and_due_date():
    original = (ROOT / "grades.html").read_text()
    assert grades(original, SELECTORS["grades"], "c")[0]["score"] == 18
    assert grades(original.replace("18/20", "19/20"), SELECTORS["grades"], "c")[0]["score"] == 19
    rows, targets = evaluations(
        (ROOT / "evaluations.html").read_text(), SELECTORS["evaluations"], "c"
    )
    assert rows[0]["due_date"].startswith("2026-11-30T23:59")
    assert rows[0]["id"] in targets


@pytest.fixture
def portal():
    import socket
    import threading
    import time

    import uvicorn

    from fake_omnivox.app import app, scenario

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    scenario["name"] = "normal"
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    assert server.started
    yield f"http://127.0.0.1:{port}", scenario
    server.should_exit = True
    thread.join(timeout=5)
    sock.close()


@pytest.mark.asyncio
async def test_real_scraper_login_incremental_and_expiry(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    assert (await authenticate(config))["login_state"] == "authenticated"
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    assert len(index.list("documents")) == 1
    assert index.list("grades")[0]["score"] == 18
    assert index.list("evaluations")[0]["instructions"].startswith("Synthetic instructions")
    scenario["name"] = "new_grade"
    await Scraper(config).run("lea")
    assert index.list("grades")[0]["score"] == 19
    scenario["name"] = "new_document"
    await Scraper(config).run("lea")
    assert len(index.list("documents")) == 2
    scenario["name"] = "layout"
    with pytest.raises(RuntimeError):
        await Scraper(config).run("lea")
    assert index.get("status", "scrape")["state"] == "failed"
    scenario["name"] = "expired"
    with pytest.raises(RuntimeError):
        await Scraper(config).run("lea")
    assert index.get("status", "scrape")["state"] == "needs_login"


@pytest.mark.asyncio
async def test_removed_document_is_tagged_not_deleted(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    scenario["name"] = "new_document"
    await Scraper(config).run("lea")
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    assert {d["id"] for d in index.list("documents")} == {"synthetic", "second"}

    scenario["name"] = "remove_document"
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    assert [d["id"] for d in index.list("documents")] == ["second"]
    gone = index.get("documents", "synthetic")
    assert gone["record_state"] == "removed" and gone["blob_path"]
    assert index.history("documents", "synthetic")[0]["tag"] == "removed"
    assert any(e["type"] == "removed" for e in index.changes_after(0))

    # An empty listing looks like a broken page: nothing may be tombstoned.
    scenario["name"] = "empty_documents"
    result = await Scraper(config).run("lea")
    assert result["state"] == "partial"
    assert {"page": "documents", "error": "removal_blocked_incomplete_listing"} in result["errors"]
    assert [d["id"] for d in index.list("documents")] == ["second"]

    # Back on the portal: the removed document is restored with its history intact.
    scenario["name"] = "new_document"
    await Scraper(config).run("lea")
    assert {d["id"] for d in index.list("documents")} == {"synthetic", "second"}
    assert [e["type"] for e in index.changes_after(0) if e["entity_id"] == "synthetic"] == [
        "created",
        "removed",
        "restored",
    ]


@pytest.mark.asyncio
async def test_reconciliation_verifies_and_catches_hidden_items(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")

    result = await Scraper(config).run("lea")
    reconciliation = result["reconciliation"]
    assert reconciliation["verified"] is True and reconciliation["problems"] == []
    # The fake grades page prints no weighted total, so grades are reported as a gap.
    assert [row["kind"] for row in reconciliation["unverifiable"]] == ["grades_weight"]
    assert reconciliation["complete"] is False
    assert index.list("portal_counts")[0]["documents"] == 1

    scenario["name"] = "new_document"
    assert (await Scraper(config).run("lea"))["reconciliation"]["verified"] is True

    scenario["name"] = "hidden_document"
    result = await Scraper(config).run("lea")
    problem = result["reconciliation"]["problems"][0]
    assert result["reconciliation"]["verified"] is False
    assert (problem["kind"], problem["expected"], problem["listed"], problem["state"]) == (
        "documents",
        2,
        1,
        "listing_mismatch",
    )
    assert index.get("status", "reconciliation")["verified"] is False


@pytest.mark.asyncio
async def test_replaced_files_links_and_library(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    await Scraper(config).run("lea")
    first = index.get("documents", "synthetic")
    library = tmp_path / "data/library"
    assert len(list(library.rglob("*.pdf"))) == 1

    # The portal replaces the file under the same id: the listing size changes.
    scenario["name"] = "replaced_document"
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    second = index.get("documents", "synthetic")
    assert second["sha256"] != first["sha256"] and second["pages"] == 2
    history = index.history("documents", "synthetic")
    assert [h["tag"] for h in history] == ["superseded", "current"]
    assert (tmp_path / "data" / history[0]["data"]["blob_path"]).exists()  # old file kept
    assert len(list(library.rglob("_superseded/*.pdf"))) == 1
    assert len(list(library.rglob("*.pdf"))) == 2

    scenario["name"] = "with_links"
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    assert result["reconciliation"]["verified"] is True
    assert index.get("documents", "link")["external_url"] == "https://example.org/a?b=1"
    assert index.get("documents", "video")["external_url"] == (
        "https://www.youtube.com/watch?v=abc123_-X"
    )
    webloc = next(library.rglob("*Web page.webloc")).read_text()
    assert "https://example.org/a?b=1" in webloc
    assert "URL=https://example.org/a?b=1" in next(library.rglob("*Web page.url")).read_text()


@pytest.mark.asyncio
async def test_home_streams_and_class_events(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")

    result = await Scraper(config).run("home")
    assert result["state"] == "ok", result
    news = index.get("news_items", "1")
    assert news["title"] == "Synthetic news" and news["body"].startswith("Body text")
    assert news["links"] == ["https://example.org/x"]
    assert {(w["service"], w["count"]) for w in index.list("whats_new_items")} == {
        ("MIO", 3),
        ("cvir_docu", 1),
    }

    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    [event] = index.list("calendar_events")
    assert (event["type"], event["weight"], event["date"], event["evaluation_ref"]) == (
        "Assessment",
        20.0,
        "2026-11-20",
        "555",
    )
    assert event["start"] == "2026-11-20" and event["title"] == "Midterm"

    scenario["name"] = "new_event"
    await Scraper(config).run("lea")
    assert len(index.list("calendar_events")) == 2
    scenario["name"] = "event_removed"  # an empty month is legitimate for events
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok", result
    assert index.list("calendar_events") == []
    assert len(index.list("calendar_events", include_removed=True)) == 2


@pytest.mark.asyncio
async def test_expired_session_relogs_in_once(portal, tmp_path, monkeypatch):
    from cegep_mcp.config import Config
    from cegep_mcp.scraper import runner
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    logins = []

    async def recover(cfg):
        logins.append(1)
        scenario["name"] = "normal"  # the fresh session works again
        return await authenticate(cfg)

    monkeypatch.setattr(runner, "authenticate", recover)
    scenario["name"] = "expired"
    assert (await runner.run_scrape(config, "courses"))["state"] == "ok"
    assert len(logins) == 1

    async def still_expired(cfg):
        logins.append(1)
        return {"login_state": "authenticated"}

    monkeypatch.setattr(runner, "authenticate", still_expired)
    scenario["name"] = "expired"
    with pytest.raises(RuntimeError):
        await runner.run_scrape(config, "courses")
    assert len(logins) == 2  # exactly one more attempt: no loop


@pytest.mark.asyncio
async def test_mio_folders_pages_bodies_and_attachments(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, mio_body_days=None)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert("messages", "tr1", {"folder": "inbox", "subject": "legacy position id"})

    result = await Scraper(config).run("mio")
    assert result["state"] == "ok", result
    inbox = index.list("messages", folder="inbox")
    assert len(inbox) == 5  # three pages of two; every page walked, legacy 'tr1' retired
    assert index.get("messages", "tr1")["record_state"] == "removed"
    assert len(index.list("messages", folder="sent")) == 2  # one is also in the inbox
    assert index.get("messages", "sent/11111111-0000-0000-0000-000000000002")[
        "message_id"
    ].startswith("1111")
    first = index.get("messages", "11111111-0000-0000-0000-000000000001")
    assert first["body"] == "Body of 11111111-0000-0000-0000-000000000001"
    assert first["body_state"] == "fetched" and first["unread"] is True
    assert first["has_attachment"] is True
    assert first["attachments"][0]["name"] == "notes.pdf"
    doc = index.get("documents", first["attachments"][0]["document_id"])
    assert doc["pages"] == 1 and doc["course_code"] == "MIO"
    assert len(list((tmp_path / "data/library").rglob("*.pdf"))) == 2  # inbox + sent attachments

    before = index.db.execute("select count(*) from change_events").fetchone()[0]
    await Scraper(config).run("mio")  # nothing new: bodies are not fetched again
    assert index.db.execute("select count(*) from change_events").fetchone()[0] == before

    # Capped bodies stay pending and are picked up later.
    index.db.execute("DELETE FROM entities WHERE kind='messages'")
    index.db.execute("DELETE FROM entity_versions WHERE kind='messages'")
    index.db.commit()
    capped = Config(root=tmp_path, base_url=url, mio_body_days=None, mio_details_per_run=2)
    capped_result = await Scraper(capped).run("mio")
    states = [m["body_state"] for m in index.list("messages", folder="inbox")]
    assert (states.count("fetched"), states.count("pending")) == (2, 3), capped_result
    await Scraper(capped).run("mio")
    states = [m["body_state"] for m in index.list("messages", folder="inbox")]
    assert states.count("fetched") == 4


@pytest.mark.asyncio
async def test_full_run_reconciles_unread_mio_with_whats_new(portal, tmp_path, monkeypatch):
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.login import authenticate
    from cegep_mcp.scraper.runner import run_scrape

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, mio_body_days=None)
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    result = await run_scrape(config, "all")
    assert result["state"] == "ok", result
    assert result["reconciliation"]["verified"] is True
    assert result["counts"]["messages_inbox"] == 5 and result["counts"]["news_items"] == 1


@pytest.mark.asyncio
async def test_mark_as_read_avoid_never_opens_unread_messages(portal, tmp_path, monkeypatch):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, mio_body_days=None, mark_as_read="avoid")
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    await Scraper(config).run("mio")
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    inbox = index.list("messages", folder="inbox")
    unread = [m for m in inbox if m["unread"]]
    assert unread and all(m["body_state"] == "unread_skipped" and "body" not in m for m in unread)
    assert all(m["body_state"] == "fetched" for m in inbox if not m["unread"])


def _login_stub(monkeypatch):
    monkeypatch.setattr(
        "cegep_mcp.scraper.login.credentials",
        lambda: {
            "username": "synthetic",
            "password": "synthetic-only",  # pragma: allowlist secret
            "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
        },
    )
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)


@pytest.mark.asyncio
async def test_transient_server_errors_are_retried_then_screenshotted(
    portal, tmp_path, monkeypatch
):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate
    from fake_omnivox.app import FAILS

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, retry_backoff=(0, 0, 0))
    _login_stub(monkeypatch)
    await authenticate(config)

    scenario["name"], FAILS["left"] = "flaky", 2  # fails twice, then recovers: no error
    result = await Scraper(config).run("lea")
    assert result["state"] == "ok" and result["errors"] == [], result
    assert len(SQLiteIndex(tmp_path / "index.sqlite3").list("documents")) == 1, result

    scenario["name"] = "down"  # never recovers: three attempts, then a private screenshot
    result = await Scraper(config).run("lea")
    assert result["state"] == "partial" and result["errors"][0]["error"] == "Transient"
    shots = list((tmp_path / "raw/screenshots").glob("*.png"))
    assert len(shots) == 1 and oct(shots[0].stat().st_mode & 0o777) == "0o600"


@pytest.mark.asyncio
async def test_three_failed_runs_mark_the_scraper_broken_until_a_manual_success(
    portal, tmp_path, monkeypatch
):
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.config import Config
    from cegep_mcp.jobs import scheduler
    from cegep_mcp.scraper.login import authenticate
    from cegep_mcp.scraper.runner import run_scrape

    url, scenario = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, retry_backoff=(0,))
    _login_stub(monkeypatch)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    scenario["name"] = "layout"
    for _ in range(3):
        with pytest.raises(RuntimeError):
            await run_scrape(config, "courses")
    health = index.get("status", "health")
    assert health["consecutive_failures"] == 3 and health["scraper_broken"] is True

    calls = []

    async def spy(cfg, scope):
        calls.append(scope)

    monkeypatch.setattr(scheduler, "run_scrape", spy)
    monkeypatch.setattr(
        scheduler,
        "datetime",
        type(
            "D",
            (),
            {"now": staticmethod(lambda tz: __import__("datetime").datetime(2026, 1, 1, 12, 0))},
        ),
    )
    await scheduler.scheduled_scrape(config)
    assert calls == []  # broken: scheduled runs stop

    scenario["name"] = "normal"
    assert (await run_scrape(config, "courses"))["state"] == "ok"
    assert index.get("status", "health")["scraper_broken"] is False


@pytest.mark.asyncio
async def test_second_login_is_the_same_trusted_device(portal, tmp_path, monkeypatch):
    import json

    from cegep_mcp.config import Config
    from cegep_mcp.scraper.browser import remembered_state
    from cegep_mcp.scraper.engine import Scraper
    from cegep_mcp.scraper.login import authenticate

    url, _ = portal
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url)
    secret = {
        "username": "synthetic",
        "password": "synthetic-only",  # pragma: allowlist secret
        "totp_secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",  # pragma: allowlist secret
    }
    monkeypatch.setattr("cegep_mcp.scraper.login.credentials", lambda: secret)
    monkeypatch.setattr("cegep_mcp.scraper.engine.random.uniform", lambda a, b: 0)
    await authenticate(config)
    state = tmp_path / "session/storage_state.json"
    names = {c["name"] for c in remembered_state(state)["cookies"]}
    assert names == {"synthetic_trusted"}  # the session cookie is not carried into a login
    # An unusable code proves the second sign-in never reaches the code page.
    secret["totp_secret"] = "not base32 !"  # pragma: allowlist secret
    await authenticate(config)
    assert state.stat().st_mode & 0o777 == 0o600
    before = state.stat().st_ino
    await Scraper(config).run("courses")
    assert state.stat().st_ino != before  # rewritten after the run
    assert {c["name"] for c in json.loads(state.read_text())["cookies"]} >= {"synthetic_trusted"}


@pytest.mark.asyncio
async def test_browser_does_not_call_itself_headless(tmp_path):
    from playwright.async_api import async_playwright

    from cegep_mcp.config import Config
    from cegep_mcp.scraper.browser import new_context

    seen = {}

    async def answer(route):
        seen.update(await route.request.all_headers())
        await route.fulfill(body="<p>ok</p>", content_type="text/html")

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        context = await new_context(browser, Config(root=tmp_path))
        await context.route("**/*", answer)
        page = await context.new_page()
        await page.goto("https://example.invalid/")
        agent = await page.evaluate("navigator.userAgent")
        await browser.close()
    assert "Chrome/" in agent
    assert "Headless" not in agent + seen["user-agent"] + seen.get("sec-ch-ua", "")
