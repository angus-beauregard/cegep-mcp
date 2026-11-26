"""Sequential, capped scraping with a default-deny network boundary."""

import asyncio
import random
import re
from datetime import UTC, datetime, timedelta
from html import unescape as html_unescape
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from cegep_mcp import library
from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex, now
from cegep_mcp.config import Config
from cegep_mcp.core import reconcile
from cegep_mcp.documents import Documents
from cegep_mcp.scraper import parsers
from cegep_mcp.scraper.browser import new_context, save_session
from cegep_mcp.scraper.guard import ReadOnlyGuard
from cegep_mcp.scraper.login import SELECTORS


def _same_page(current: str, expected: str) -> bool:
    """Compare host and path only; Chromium re-encodes redirect query strings."""
    a, b = urlsplit(current), urlsplit(expected)
    return (a.hostname, a.path.lower()) == (b.hostname, b.path.lower())


class Transient(Exception):
    """A failure worth retrying (server error), as opposed to a changed layout."""


class Scraper:
    def __init__(self, config: Config):
        self.config = config
        self.index = SQLiteIndex(config.root / "index.sqlite3")
        self.docs = Documents(LocalBlobs(config.root / "data"), self.index)
        college = (urlsplit(config.base_url).hostname or "").split(".")[0]
        self.guard = ReadOnlyGuard(
            {
                f"{college}.omnivox.ca",
                f"{college}-lea.omnivox.ca",
                f"{college}-mio.omnivox.ca",
                f"{college}-estd.omnivox.ca",
            },
            config.max_requests,
            local_origin=config.base_url
            if urlsplit(config.base_url).hostname in ("127.0.0.1", "localhost", "::1")
            else None,
        )
        self.counts: dict[str, int] = {}
        self.errors: list[dict] = []
        self.checks: list[dict] = []
        self.last_status = 200
        self.mio_claimed: dict[str, str] = {}
        self.expected_unread_mio: int | None = None

    async def visit(self, page, url: str):
        """Load a page politely. Transient failures are retried twice with backoff; a session
        that needs signing in again is never retried here."""
        self.guard.approve_read(url)
        last: Exception | None = None
        for pause in self.config.retry_backoff:
            if pause:
                await asyncio.sleep(pause)
            try:
                return await self._visit_once(page, url)
            except RuntimeError:
                raise  # needs_login
            except (PlaywrightError, Transient) as error:
                last = error
        await self.capture_failure(page)
        raise last or Transient("visit failed")

    async def _visit_once(self, page, url: str):
        await asyncio.sleep(random.uniform(1, 3))
        self.last_status = 200
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        for _ in range(8):
            target = self.guard.redirects.get(page.url)
            if not target:
                break
            await page.wait_for_url(
                lambda current, expected=target: _same_page(current, expected),
                wait_until="domcontentloaded",
                timeout=30000,
            )
        if "/Login/" in page.url or "/mfa/" in page.url:
            self.guard.needs_login = True
            raise RuntimeError("needs_login")
        if self.last_status >= 500:
            raise Transient(f"server error {self.last_status}")
        return await page.content()

    def note_status(self, response) -> None:
        """Remember the status of the latest page (document) load, redirects included."""
        if (
            response.request.resource_type == "document"
            and response.request.frame.parent_frame is None
        ):
            self.last_status = response.status

    async def capture_failure(self, page) -> None:
        """Keep a private screenshot of the failing page (outside the repository, owner-only)."""
        try:
            folder = self.config.root / "raw" / "screenshots"
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = folder / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.png"
            await page.screenshot(path=str(path), timeout=5000)
            path.chmod(0o600)
            for old in sorted(folder.glob("*.png"))[:-20]:
                old.unlink()
        except Exception:
            pass  # a missing screenshot must never hide the original failure

    def save(self, kind, records, scope: dict | None = None):
        for record in records:
            self.index.upsert(kind, record["id"], record)
        self.counts[kind] = self.counts.get(kind, 0) + len(records)
        if scope is not None:
            self.reconcile(
                kind,
                {record["id"] for record in records},
                scope,
                allow_empty=kind == "calendar_events",
            )

    def reconcile(
        self, kind: str, seen: set[str], scope: dict, allow_empty: bool = False
    ) -> list[str]:
        """Tag items missing from a complete listing as removed, never delete them.

        Refuses when the listing is empty or would remove most of what we hold, since
        that pattern means a partial or broken page rather than real removals.
        """
        active = {item["id"] for item in self.index.list(kind, **scope)}
        missing = active - seen
        if not missing:
            return []
        if (not seen and not allow_empty) or len(missing) > max(3, len(active) // 2):
            self.errors.append({"page": kind, "error": "removal_blocked_incomplete_listing"})
            return []
        gone = self.index.mark_missing(kind, seen, **scope)
        if kind == "documents":
            for identity in gone:
                library.retire(self.docs.blobs, self.index.get("documents", identity))
        return gone

    async def run(self, scope="courses"):
        session = self.config.root / "session/storage_state.json"
        if not session.exists():
            self.guard.needs_login = True
            raise RuntimeError("needs_login")
        self.index.upsert("status", "scrape", {"state": "running", "started_at": now()})
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await new_context(
                browser, self.config, storage_state=str(session), service_workers="block"
            )
            await context.route("**/*", self.guard.route)
            page = await context.new_page()
            page.on("response", self.note_status)
            try:
                home_html = await self.visit(page, self.config.base_url + "/intr/")
                if scope in ("all", "home"):
                    try:
                        await self.read_home(context, page, home_html)
                    except Exception as error:
                        self.errors.append({"page": "home", "error": type(error).__name__})
                    await self.visit(page, self.config.base_url + "/intr/")
                    if scope == "home":
                        self.refresh_derived()
                        return self.finish_partial("home")
                mio = await page.locator(SELECTORS["home"]["mio"]).first.get_attribute("href")
                if scope == "mio":
                    await self.read_mio(context, page, urljoin(self.config.base_url, mio))
                    self.refresh_derived()
                    return self.finish_partial("mio")
                lea = await page.locator(SELECTORS["home"]["lea"]).first.get_attribute("href")
                await self.visit(page, urljoin(self.config.base_url, lea))
                landing = await page.content()
                records, targets = parsers.courses(landing, SELECTORS["courses"], page.url)
                expected = parsers.portal_counts(
                    landing, SELECTORS["courses"], SELECTORS.get("counts", {})
                )
                self.save("courses", records)
                for course in records:
                    self.save(
                        "schedule_items",
                        parsers.schedule_from(course["description"], course["id"], course["name"]),
                        {"course_id": course["id"]},
                    )
                for course in records:
                    self.index.upsert("portal_counts", course["id"], expected[course["id"]])
                if scope != "courses":
                    for n, course in enumerate(records, 1):
                        for kind, url in targets[course["id"]].items():
                            try:
                                await self.read_course_page(
                                    context, page, course, n, kind, url, expected[course["id"]]
                                )
                            except Exception as error:
                                self.errors.append({"page": kind, "error": type(error).__name__})
                                self.page_failed(course, n, kind, expected[course["id"]])
                    if scope == "all":
                        await self.read_mio(context, page, urljoin(self.config.base_url, mio))
                state = "partial" if self.errors else "ok"
                result = {
                    "state": state,
                    "last_scrape": now(),
                    "counts": self.counts,
                    "errors": self.errors,
                    "requests": self.guard.requests,
                    "blocked_requests": self.guard.blocked,
                    "blocked_paths": sorted(self.guard.blocked_paths)[:12],
                }
                if scope != "courses":
                    result["reconciliation"] = self.finish_reconciliation()
                    self.refresh_derived()
                self.index.upsert("status", "scrape", result)
                return result
            except Exception as error:
                self.index.upsert(
                    "status",
                    "scrape",
                    {
                        "state": "needs_login" if self.guard.needs_login else "failed",
                        "error": str(error)
                        if isinstance(error, parsers.LayoutChanged)
                        else type(error).__name__,
                        "last_attempt": now(),
                    },
                )
                raise RuntimeError("Scrape failed; inspect doctor for safe diagnostics") from None
            finally:
                await context.unroute_all(behavior="ignoreErrors")
                if not self.guard.needs_login:
                    await self.keep_session(context, session)
                await browser.close()

    async def keep_session(self, context, path) -> None:
        """Keep cookies the portal refreshed during the run."""
        try:
            await save_session(context, path)
        except Exception:
            pass  # the previous session file stays valid

    def page_failed(self, course, number, kind, expected):
        """A page we could not read can never count as verified."""
        names = {"documents": "documents", "evaluations": "assignments"}
        if kind in names and not any(
            c["course"] == f"course {number}" and c["kind"] == names[kind] for c in self.checks
        ):
            held = len(self.index.list(kind, course_id=course["id"]))
            self.checks.append(
                reconcile.check(
                    f"course {number}", names[kind], expected.get(names[kind]), None, held
                )
            )

    def refresh_derived(self) -> None:
        """Outline data points, tags and the cross-stream search table (all derived)."""
        from cegep_mcp import outline

        try:
            outline.refresh(self.index, self.docs.blobs)
            self.index.rebuild_derived()
        except Exception as error:
            self.errors.append({"page": "derived", "error": type(error).__name__})

    def finish_partial(self, name: str) -> dict:
        result = {
            "state": "partial" if self.errors else "ok",
            "counts": self.counts,
            "errors": self.errors,
        }
        self.index.upsert("status", name, dict(result, last_scrape=now()))
        return result

    def finish_reconciliation(self) -> dict:
        summary = reconcile.summarize(self.checks)
        keys = ("course", "kind", "expected", "listed", "indexed", "state")
        compact = {
            "verified": summary["verified"],
            "complete": summary["complete"],
            "checked": len(summary["rows"]),
            "problems": [{k: row[k] for k in keys} for row in summary["problems"]],
            "unverifiable": [{k: row[k] for k in keys} for row in summary["unverifiable"]],
        }
        self.index.upsert("status", "reconciliation", dict(compact, checked_at=now()))
        return compact

    async def read_course_page(self, context, page, course, number, kind, url, expected):
        html = await self.visit(page, url)
        scope = {"course_id": course["id"]}
        label = f"course {number}"
        if kind == "grades":
            items = parsers.grades(html, SELECTORS["grades"], course["id"])
            self.save(kind, items, scope)
            scored = [i for i in items if i["score"] is not None and i["maximum"]]
            weight_total = expected.get("grade_weight_total")
            if any(i["category_drops_lowest"] for i in items):
                weight_total = None  # nominal weights cannot sum to the portal total
            self.checks.append(
                reconcile.check(
                    label,
                    "grades_weight",
                    weight_total,
                    round(sum(i["weight"] or 0 for i in scored), 2),
                    None,
                    tolerance=0.06,
                )
            )
        elif kind == "evaluations":
            items, details = parsers.evaluations(html, SELECTORS["evaluations"], course["id"])
            base = page.url
            for item in items:
                if item["id"] in details:
                    detail = await self.visit(page, urljoin(base, details[item["id"]]))
                    element = BeautifulSoup(detail, "html.parser").select_one("#lblEnonce")
                    item["instructions"] = element.get_text("\n", strip=True) if element else None
            self.save(kind, items, scope)
            self.checks.append(
                reconcile.check(
                    label,
                    "assignments",
                    expected.get("assignments"),
                    len(items),
                    len(self.index.list("evaluations", **scope)),
                )
            )
        elif kind == "calendar_events":
            await self.read_events(page, course, html)
        elif kind == "documents":
            if "ListeDocuments.aspx" not in page.url:
                raise ValueError("Document listing did not load")
            items, downloads = parsers.documents(html, SELECTORS["lea"], course["id"], page.url)
            await self.save_documents(context, course, items, downloads)
            self.counts[kind] = self.counts.get(kind, 0) + len(items)
            self.reconcile("documents", {item["id"] for item in items}, scope)
            self.checks.append(
                reconcile.check(
                    label,
                    "documents",
                    expected.get("documents"),
                    len(items),
                    len(self.index.list("documents", **scope)),
                )
            )

    FINGERPRINT = ("listed_file", "listed_size", "posted_at")

    async def read_events(self, page, course, first_html):
        """Walk the class calendar month by month, using the page's own previous/next links."""
        selectors = SELECTORS["events"]
        start = parsers.calendar_month(first_html, selectors, course["id"])
        base = page.url
        self.save_events(course["id"], start)
        for key, steps in (
            ("prev", self.config.events_months_back),
            ("next", self.config.events_months_ahead),
        ):
            month = start
            for _ in range(steps):
                if not month[key]:
                    break
                html = await self.visit(page, urljoin(base, month[key]))
                month = parsers.calendar_month(html, selectors, course["id"])
                self.save_events(course["id"], month)

    def save_events(self, course_id: str, month: dict) -> None:
        for event in month["events"]:
            event["start"] = event["date"]
        scope = {"course_id": course_id, "month": month["month"]}
        self.save("calendar_events", month["events"], scope)

    async def read_home(self, context, page, home_html):
        base = page.url
        selectors = SELECTORS["news"]
        cards, targets = parsers.news_cards(home_html, selectors, base)
        listing = BeautifulSoup(home_html, "html.parser").select_one(selectors["list_link"])
        if listing and listing.get("href"):
            list_html = await self.fetch_page(context, urljoin(base, str(listing["href"])))
            more, more_targets = parsers.news_cards(list_html, selectors, base)
            cards += [c for c in more if c["id"] not in targets]
            targets |= more_targets
        for card in cards:
            try:
                known = self.index.get("news_items", card["id"])
            except ValueError:
                known = None
            if known is not None and known.get("body") is not None:
                self.index.upsert("news_items", card["id"], known | card)
                continue
            detail = parsers.news_detail(
                await self.fetch_page(context, targets[card["id"]]), selectors
            )
            self.index.upsert("news_items", card["id"], card | detail)
        self.counts["news_items"] = len(cards)
        url = re.search(r'url:\s*"(/intr/webpart\.ajax\?IdWebPart=[^"]+)"', home_html)
        if not url:
            raise parsers.LayoutChanged("home: what's new loader missing")
        panel = await self.fetch_page(context, urljoin(base, html_unescape(url[1])))
        items = parsers.whats_new(panel, SELECTORS["whats_new"])
        self.save("whats_new_items", items)
        self.expected_unread_mio = next((i["count"] for i in items if i["service"] == "MIO"), 0)
        self.reconcile("whats_new_items", {i["id"] for i in items}, {}, allow_empty=True)

    async def save_documents(self, context, course, items, downloads):
        for item in items:
            item = dict(
                item,
                course_code=course["code"],
                course_name=course["name"],
                teacher=course.get("teacher"),
            )
            try:
                known = self.index.get("documents", item["id"])
            except ValueError:
                known = None
            try:
                if item["kind"] == "file":
                    changed = known is not None and any(
                        known.get(k) is not None and known.get(k) != item.get(k)
                        for k in self.FINGERPRINT
                    )
                    if known is None or changed or not known.get("blob_path"):
                        await self.download(context, course, item, downloads[item["id"]])
                        continue
                elif item["kind"] == "video" and not (known or {}).get("external_url"):
                    html = await self.fetch_page(context, downloads[item["id"]])
                    item = dict(item, external_url=parsers.video_target(html))
                record = (known or {}) | item
                self.index.upsert("documents", item["id"], record)
                library.place(self.docs.blobs, self.index.get("documents", item["id"]))
            except Exception as error:
                # One bad item must not hide the rest; it is retried on the next run.
                self.errors.append(
                    {"page": "documents", "error": type(error).__name__, "item": item["id"]}
                )

    async def fetch_page(self, context, target: str) -> str:
        await asyncio.sleep(random.uniform(1, 3))
        if not self.guard.permits(target, "GET", "document"):
            raise ValueError("Blocked route")
        self.guard.requests += 1
        if self.guard.requests > self.config.max_requests:
            raise RuntimeError("Request cap reached")
        response = await context.request.get(target, max_redirects=0)
        if response.status != 200:
            raise RuntimeError("Page fetch failed")
        return await response.text()

    async def download(self, context, course, item, target):
        await asyncio.sleep(random.uniform(1, 3))
        if not self.guard.permits(target, "GET", "document"):
            raise ValueError("Blocked document route")
        self.guard.requests += 1
        if self.guard.requests > self.config.max_requests:
            raise RuntimeError("Request cap reached")
        response = await context.request.get(target, max_redirects=0)
        if response.status != 200:
            raise RuntimeError("Document download failed")
        content_type = response.headers.get("content-type", "")
        if "text/html" in content_type:
            raise RuntimeError("Document returned HTML")
        header = response.headers.get("content-disposition", "")
        filename = re.search(
            r'filename\*?=(?:UTF-8\x27\x27)?["\x27]?([^";]+)', header, re.IGNORECASE
        )
        name = (
            unquote(filename[1])
            if filename
            else item.get("listed_file")
            or item["title"] + (".pdf" if "pdf" in content_type else ".bin")
        )
        metadata = dict(
            item,
            course_code=course["code"],
            course_name=course["name"],
            teacher=course.get("teacher"),
            source_page=urlsplit(target).path,
        )
        record = self.docs.ingest(item["id"], name, await response.body(), metadata)
        library.place(self.docs.blobs, record)

    FOLDERS = {
        "SEARCH_FOLDER_MioRecu": "inbox",
        "SEARCH_FOLDER_MioEnvoye": "sent",
        "SEARCH_FOLDER_Brouillon": "drafts",
        "SEARCH_FOLDER_MioSupprimer": "deleted",
    }

    @staticmethod
    def _folder_url(base: str, folder: str, path: str | None = None, **extra: str) -> str:
        parts = urlsplit(base)
        query = dict(parse_qsl(parts.query))
        query.pop("NomCategorie", None)
        query.update(extra)
        if folder:
            query["NomCategorie"] = folder
        return urlunsplit(parts._replace(path=path or parts.path, query=urlencode(query)))

    async def read_mio(self, context, page, url):
        await self.visit(page, url)
        inbox = page.frame_locator('[name="frMilieu"]').frame_locator('[name="FrListeHaut"]')
        await inbox.locator("#lstMIO").wait_for(state="attached")
        frame = page.frame(name="FrListeHaut")
        if not frame:
            raise parsers.LayoutChanged("MIO inbox frame missing")
        base = frame.url
        budget = {"details": self.config.mio_details_per_run}
        for folder, name in self.FOLDERS.items():
            try:
                await self.read_mio_folder(context, page, frame, base, folder, name, budget)
            except Exception as error:
                # A problem in one folder is recorded, and the other folders still run.
                detail = f": {error}" if isinstance(error, parsers.LayoutChanged) else ""
                self.errors.append({"page": f"mio_{name}", "error": type(error).__name__ + detail})

    async def _open_folder(self, page, frame, base: str, folder: str) -> None:
        if folder == "SEARCH_FOLDER_MioRecu":
            return
        async with page.expect_event(
            "framenavigated", predicate=lambda f: f == frame, timeout=20000
        ):
            await frame.evaluate(
                "(u) => { setTimeout(() => { window.location.href = u }, 0) }",
                self._folder_url(base, folder),
            )

    async def first_page(self, page, mio_url: str, folder: str) -> list[dict]:
        """The first page of one MIO folder, read-only (used to confirm a sent message)."""
        await self.visit(page, mio_url)
        await (
            page.frame_locator('[name="frMilieu"]')
            .frame_locator('[name="FrListeHaut"]')
            .locator("#lstMIO")
            .wait_for(state="attached")
        )
        frame = page.frame(name="FrListeHaut")
        if frame is None:
            raise parsers.LayoutChanged("MIO list frame missing")
        await self._open_folder(page, frame, frame.url, folder)
        await frame.locator("#lstMIO").wait_for(state="attached")
        return await self.settled_rows(frame)

    async def read_mio_folder(self, context, page, frame, base, folder, name, budget):
        await self._open_folder(page, frame, base, folder)
        await frame.locator("#lstMIO").wait_for(state="attached")
        seen: dict[str, dict] = {}
        complete = False
        for number in range(self.config.mio_max_pages):
            rows = await self.settled_rows(frame)
            fresh = [r for r in rows if r["id"] not in seen]
            if not fresh:
                complete = True
                break
            for row in fresh:
                seen[row["id"]] = row
            nxt = frame.locator("a[href*=btnChangerPage]", has_text=re.compile(r"^\s*>\s*$"))
            if await nxt.count() == 0:
                complete = True  # no "next" link: this was the last page
                break
            await asyncio.sleep(random.uniform(1, 3))
            first_id = rows[0]["id"] if rows else None
            await nxt.first.click(timeout=15000)
            await self.wait_for_new_page(frame, first_id)
        messages = list(seen.values())
        if name == "inbox" and complete and self.expected_unread_mio is not None:
            unread = sum(1 for row in messages if row["unread"])
            self.checks.append(
                reconcile.check("mio", "unread_messages", self.expected_unread_mio, unread, None)
            )
        for row in messages:
            row["folder"] = name
            row["message_id"] = row["id"]
            # The same message can sit in two folders (e.g. sent and inbox): keep both.
            if self.mio_claimed.setdefault(row["id"], name) != name:
                row["id"] = f"{name}/{row['id']}"
            await self.mio_message(context, base, folder, row, budget)
        self.counts[f"messages_{name}"] = len(messages)
        if complete:
            keys = {m["id"] for m in messages}
            self.reconcile("messages", keys, {"folder": name}, allow_empty=True)
        else:
            self.errors.append({"page": f"mio_{name}", "error": "page_limit_reached"})

    async def settled_rows(self, frame, attempts: int = 12) -> list[dict]:
        """Parse the list only once it has stopped changing: a slow machine can otherwise read a
        page that is still rendering and see half a row."""
        selectors = SELECTORS["mio"]
        previous: list[dict] | None = None
        for _ in range(attempts):
            try:
                rows = parsers.mio_rows(await frame.content(), selectors)
            except parsers.LayoutChanged:
                rows = None
            if (
                rows is not None
                and previous is not None
                and [r["id"] for r in rows] == [r["id"] for r in previous]
            ):
                return rows
            previous = rows
            await asyncio.sleep(0.8)
        return parsers.mio_rows(await frame.content(), selectors)  # last read decides (may raise)

    async def wait_for_new_page(self, frame, previous_first_id, timeout=30.0):
        """The pager reloads the list in place; wait until its first message changes."""
        pattern = re.compile(r'data-message="([^"]+)"')
        waited = 0.0
        while waited < timeout:
            await asyncio.sleep(0.5)
            waited += 0.5
            try:
                found = pattern.search(await frame.content())
            except Exception:
                continue  # frame is mid-reload
            if found and found[1] != previous_first_id:
                return
        raise TimeoutError("MIO page did not change")

    def _wants_body(self, row: dict) -> bool:
        days = self.config.mio_body_days
        if days is None or not row.get("date"):
            return True
        return row["date"] >= (datetime.now(UTC) - timedelta(days=days)).date().isoformat()

    async def mio_message(self, context, base, folder, row, budget):
        try:
            known = self.index.get("messages", row["id"])
        except ValueError:
            known = None
        record = (known or {}) | row
        if known and known.get("body_state") == "fetched":
            self.index.upsert("messages", row["id"], record)
            return
        if self.config.mark_as_read == "avoid" and row.get("unread"):
            record["body_state"] = "unread_skipped"  # opening it would mark it read
        elif not self._wants_body(row):
            record["body_state"] = "outside_window"
        elif budget["details"] <= 0:
            record["body_state"] = "pending"
        else:
            budget["details"] -= 1
            detail_url = self._folder_url(
                base,
                "",
                "/WebApplication/Module.MIOE/Commun/Message/MioDetail.aspx",
                m=row["message_id"],
                c=folder,
            )
            try:
                html = await self.fetch_page(context, detail_url)
                detail = parsers.mio_detail(html, SELECTORS["mio"], detail_url)
                attachments = []
                for attachment in detail.pop("attachments"):
                    attachments.append(await self.mio_attachment(context, row, attachment))
                record |= detail | {"attachments": attachments, "body_state": "fetched"}
            except Exception as error:
                record["body_state"] = "pending"
                self.errors.append({"page": "mio_message", "error": type(error).__name__})
        self.index.upsert("messages", row["id"], record)

    async def mio_attachment(self, context, row, attachment):
        entry = {"id": attachment["id"], "name": attachment["name"]}
        try:
            await asyncio.sleep(random.uniform(1, 3))
            if not self.guard.permits(attachment["url"], "GET", "document"):
                raise ValueError("Blocked attachment route")
            self.guard.requests += 1
            response = await context.request.get(attachment["url"], max_redirects=0)
            if response.status != 200:
                raise RuntimeError("Attachment download failed")
            record = self.docs.ingest(
                f"mio-{attachment['id']}",
                attachment["name"],
                await response.body(),
                {
                    "course_id": "mio",
                    "course_code": "MIO",
                    "course_name": "MIO messages",
                    "category": f"{row['folder']} - {row['sender'] or 'unknown'}",
                    "title": attachment["name"],
                    "posted_at": row.get("date_text"),
                    "kind": "file",
                    "source": "mio",
                    "message_id": row["id"],
                },
            )
            library.place(self.docs.blobs, record)
            entry |= {"document_id": record["id"], "sha256": record["sha256"]}
        except Exception as error:
            entry["error"] = type(error).__name__
            self.errors.append({"page": "mio_attachment", "error": type(error).__name__})
        return entry
