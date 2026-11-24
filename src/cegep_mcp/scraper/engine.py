"""Sequential, capped scraping with a default-deny network boundary."""

import asyncio
import random
import re
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex, now
from cegep_mcp.config import Config
from cegep_mcp.documents import Documents
from cegep_mcp.scraper import parsers
from cegep_mcp.scraper.guard import ReadOnlyGuard
from cegep_mcp.scraper.login import SELECTORS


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

    async def visit(self, page, url: str):
        self.guard.approve_read(url)
        await asyncio.sleep(random.uniform(1, 3))
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        for _ in range(8):
            target = self.guard.redirects.get(page.url)
            if not target:
                break
            await page.wait_for_url(target, wait_until="domcontentloaded", timeout=30000)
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
        return self.index.mark_missing(kind, seen, **scope)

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
                records, targets = parsers.courses(
                    await page.content(), SELECTORS["courses"], page.url
                )
                self.save("courses", records)
                if scope != "courses":
                    for course in records:
                        for kind, url in targets[course["id"]].items():
                            if kind == "calendar_events":
                                continue
                            try:
                                html = await self.visit(page, url)
                                if kind == "grades":
                                    self.save(
                                        kind,
                                        parsers.grades(html, SELECTORS["grades"], course["id"]),
                                        {"course_id": course["id"]},
                                    )
                                elif kind == "evaluations":
                                    items, details = parsers.evaluations(
                                        html, SELECTORS["evaluations"], course["id"]
                                    )
                                    base = page.url
                                    for item in items:
                                        if item["id"] in details:
                                            detail = await self.visit(
                                                page, urljoin(base, details[item["id"]])
                                            )
                                            soup = BeautifulSoup(detail, "html.parser")
                                            element = soup.select_one("#lblEnonce")
                                            item["instructions"] = (
                                                element.get_text("\n", strip=True)
                                                if element
                                                else None
                                            )
                                    self.save(kind, items, {"course_id": course["id"]})
                                elif kind == "documents":
                                    if "ListeDocuments.aspx" not in page.url:
                                        raise ValueError("Document listing did not load")
                                    items, downloads = parsers.documents(
                                        html, SELECTORS["lea"], course["id"], page.url
                                    )
                                    for item in items:
                                        try:
                                            known = self.index.get("documents", item["id"])
                                        except ValueError:
                                            known = None
                                        if known is not None:
                                            self.index.upsert("documents", item["id"], known | item)
                                            continue
                                        await asyncio.sleep(random.uniform(1, 3))
                                        target = downloads[item["id"]]
                                        if not self.guard.permits(target, "GET", "document"):
                                            raise ValueError("Blocked document route")
                                        self.guard.requests += 1
                                        if self.guard.requests > self.config.max_requests:
                                            raise RuntimeError("Request cap reached")
                                        response = await context.request.get(
                                            target, max_redirects=0
                                        )
                                        if response.status != 200:
                                            raise RuntimeError("Document download failed")
                                        content_type = response.headers.get("content-type", "")
                                        if "text/html" in content_type:
                                            raise RuntimeError("Document returned HTML")
                                        header = response.headers.get("content-disposition", "")
                                        filename = re.search(
                                            r'filename\*?=(?:UTF-8\x27\x27)?["\x27]?([^";]+)',
                                            header,
                                            re.IGNORECASE,
                                        )
                                        name = (
                                            unquote(filename[1])
                                            if filename
                                            else item["title"]
                                            + (".pdf" if "pdf" in content_type else ".bin")
                                        )
                                        metadata = dict(
                                            item,
                                            course_code=course["code"],
                                            course_name=course["name"],
                                            source_page=urlsplit(target).path,
                                        )
                                        self.docs.ingest(
                                            item["id"], name, await response.body(), metadata
                                        )
                                    self.counts[kind] = self.counts.get(kind, 0) + len(items)
                                    self.reconcile(
                                        "documents",
                                        {item["id"] for item in items},
                                        {"course_id": course["id"]},
                                    )
                            except Exception as error:
                                self.errors.append({"page": kind, "error": type(error).__name__})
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
                await browser.close()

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
