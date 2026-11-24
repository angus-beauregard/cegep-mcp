"""Sequential, capped scraping with a default-deny network boundary."""

import asyncio
import random
import re
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from cegep_mcp import library
from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex, now
from cegep_mcp.config import Config
from cegep_mcp.core import reconcile
from cegep_mcp.documents import Documents
from cegep_mcp.scraper import parsers
from cegep_mcp.scraper.guard import ReadOnlyGuard
from cegep_mcp.scraper.login import SELECTORS


def _same_page(current: str, expected: str) -> bool:
    """Compare host and path only; Chromium re-encodes redirect query strings."""
    a, b = urlsplit(current), urlsplit(expected)
    return (a.hostname, a.path.lower()) == (b.hostname, b.path.lower())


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

    async def visit(self, page, url: str):
        self.guard.approve_read(url)
        await asyncio.sleep(random.uniform(1, 3))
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
        return await page.content()

    def save(self, kind, records, scope: dict | None = None):
        for record in records:
            self.index.upsert(kind, record["id"], record)
        self.counts[kind] = self.counts.get(kind, 0) + len(records)
        if scope is not None:
            self.reconcile(kind, {record["id"] for record in records}, scope)

    def reconcile(self, kind: str, seen: set[str], scope: dict) -> list[str]:
        """Tag items missing from a complete listing as removed, never delete them.

        Refuses when the listing is empty or would remove most of what we hold, since
        that pattern means a partial or broken page rather than real removals.
        """
        active = {item["id"] for item in self.index.list(kind, **scope)}
        missing = active - seen
        if not missing:
            return []
        if not seen or len(missing) > max(3, len(active) // 2):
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
            context = await browser.new_context(storage_state=str(session), service_workers="block")
            await context.route("**/*", self.guard.route)
            page = await context.new_page()
            try:
                await self.visit(page, self.config.base_url + "/intr/")
                mio = await page.locator(SELECTORS["home"]["mio"]).first.get_attribute("href")
                if scope == "mio":
                    await self.read_mio(page, urljoin(self.config.base_url, mio))
                    mio_result = {"state": "partial", "counts": self.counts, "errors": self.errors}
                    self.index.upsert("status", "mio", mio_result)
                    return mio_result
                lea = await page.locator(SELECTORS["home"]["lea"]).first.get_attribute("href")
                await self.visit(page, urljoin(self.config.base_url, lea))
                landing = await page.content()
                records, targets = parsers.courses(landing, SELECTORS["courses"], page.url)
                expected = parsers.portal_counts(
                    landing, SELECTORS["courses"], SELECTORS.get("counts", {})
                )
                self.save("courses", records)
                for course in records:
                    self.index.upsert("portal_counts", course["id"], expected[course["id"]])
                if scope != "courses":
                    for n, course in enumerate(records, 1):
                        for kind, url in targets[course["id"]].items():
                            if kind == "calendar_events":
                                continue
                            try:
                                await self.read_course_page(
                                    context, page, course, n, kind, url, expected[course["id"]]
                                )
                            except Exception as error:
                                self.errors.append({"page": kind, "error": type(error).__name__})
                                self.page_failed(course, n, kind, expected[course["id"]])
                    if scope == "all":
                        await self.read_mio(page, urljoin(self.config.base_url, mio))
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
                await browser.close()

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

    async def read_mio(self, page, url):
        await self.visit(page, url)
        selectors = SELECTORS["mio"]
        inbox = page.frame_locator('[name="frMilieu"]').frame_locator('[name="FrListeHaut"]')
        await inbox.locator("#lstMIO").wait_for()
        frame = page.frame(name="FrListeHaut")
        if not frame:
            self.errors.append({"page": "messages", "error": "Missing inbox frame"})
            return
        rows = frame.locator(SELECTORS["mio"]["rows"])
        cached = {message["id"]: message for message in self.index.list("messages", folder="inbox")}
        self.errors.append({"page": "messages", "error": "Inbox pagination coverage unverified"})
        for n in range(await rows.count()):
            row = rows.nth(n)
            subject = await row.locator(SELECTORS["mio"]["subject"]).inner_text()
            sender = await row.locator(SELECTORS["mio"]["sender"]).inner_text()
            date = await row.locator(SELECTORS["mio"]["date"]).inner_text()
            identity = await row.get_attribute("id") or parsers.stable(sender, subject, date)
            unread = "newmsg" in (await row.get_attribute("class") or "")
            if identity in cached:
                continue
            detail = page.frame(name="FrListeBas")
            if not detail:
                raise parsers.LayoutChanged("MIO detail frame missing")
            await asyncio.sleep(random.uniform(1, 3))
            async with page.expect_event("framenavigated", predicate=lambda frame: frame == detail):
                await row.locator(selectors["subject"]).click()
            body = await detail.locator(selectors["body"]).inner_text()
            attachments = await detail.locator(selectors["attachments"]).all_text_contents()
            self.save(
                "messages",
                [
                    {
                        "id": identity,
                        "subject": subject,
                        "sender": sender,
                        "date": date,
                        "unread": unread,
                        "folder": "inbox",
                        "body": body,
                        "attachments": [
                            {"name": name.strip()} for name in attachments if name.strip()
                        ],
                    }
                ],
            )
