"""Compose and send one approved MIO message through the real compose page.

Only reachable from sending.deliver(), which has already checked the approval. The network
guard is armed for this one message: the final Send request is blocked until the form has been
filled and the recipient verified, and it can fire only once. Nothing here ever retries a send."""

import asyncio
import re
from html import escape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from playwright.async_api import async_playwright

from cegep_mcp.config import Config
from cegep_mcp.core.tags import fold
from cegep_mcp.scraper.browser import new_context
from cegep_mcp.scraper.engine import Scraper
from cegep_mcp.scraper.login import SELECTORS

COMPOSE_PATH = "/WebApplication/Module.MIOE/Commun/Composer/NouveauMessage.ashx"


class SendError(Exception):
    """The message was NOT sent (raised only before the final Send is clicked)."""


def name_tokens(name: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", fold(name)))


async def pick_recipient(context, page, name: str) -> None:
    """Search the recipient picker for the name and select the single exact match."""
    box = page.locator("#ctl00_cntFormulaire_txtFastFind")
    await box.fill(name)
    async with context.expect_page(timeout=20000) as opened:
        await box.press("Enter")
    popup = await opened.value
    try:
        await popup.wait_for_load_state("domcontentloaded")
        await popup.locator("span.ItemSelectionne").first.wait_for(timeout=20000)
        wanted = name_tokens(name)
        matches = []
        entries = popup.locator("span.ItemSelectionne")
        for n in range(await entries.count()):
            text = await entries.nth(n).inner_text()
            if name_tokens(text) == wanted:
                matches.append(entries.nth(n))
        if len(matches) != 1:
            raise SendError(f"The recipient search found {len(matches)} exact matches, not 1")
        await matches[0].click()
        await asyncio.sleep(0.8)
        async with popup.expect_event("close", timeout=20000):
            await popup.locator("#btnSauvegarder").click()
    finally:
        if not popup.is_closed():
            await popup.close()
    await page.wait_for_load_state("domcontentloaded")
    await asyncio.sleep(1.5)


async def compose(config: Config, to: str, subject: str, body: str, final: bool) -> dict:
    """Fill the compose form. With final=False it stops before Send and discards the page."""
    session = config.root / "session/storage_state.json"
    if not session.exists():
        raise SendError("Not signed in: run `cegep-mcp login`")
    scraper = Scraper(config)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await new_context(
            browser, config, storage_state=str(session), service_workers="block"
        )
        await context.route("**/*", scraper.guard.route)
        page = await context.new_page()
        page.on("response", scraper.note_status)
        clicked_final = False
        try:
            home = await scraper.visit(page, config.base_url + "/intr/")
            mio = BeautifulSoupHref(home, SELECTORS["home"]["mio"])
            await scraper.visit(page, urljoin(config.base_url, mio))
            frame = page.frame(name="FrListeHaut")
            if frame is None:
                await (
                    page.frame_locator('[name="frMilieu"]')
                    .frame_locator('[name="FrListeHaut"]')
                    .locator("#lstMIO")
                    .wait_for(state="attached")
                )
                frame = page.frame(name="FrListeHaut")
            if frame is None:
                raise SendError("MIO list frame not found")
            parts = urlsplit(frame.url)
            query = {k: v for k, v in parse_qsl(parts.query) if k in ("C", "E", "L", "Ref")}
            url = urlunsplit(parts._replace(path=COMPOSE_PATH, query=urlencode(query)))
            scraper.guard.arm_send()
            await scraper._visit_once(page, url)
            await pick_recipient(context, page, to)
            shown = await page.locator("#ctl00_cntFormulaire_trDestinataire").inner_text()
            if name_tokens(to) - name_tokens(shown):
                raise SendError("The recipient did not appear on the message")
            await page.locator("#ctl00_cntFormulaire_txtSujet").fill(subject)
            editor = page.frame_locator("#ctl00_cntFormulaire_ftbMioNouveau_contentIframe")
            html = "".join(f"<div>{escape(line) or '<br>'}</div>" for line in body.split("\n"))
            await editor.locator("body").evaluate("(el, h) => { el.innerHTML = h }", html)
            result = {"recipient_confirmed": True, "subject_set": True}
            if not final:
                return result | {"state": "prepared_not_sent"}
            scraper.guard.allow_final_send()
            clicked_final = True
            await page.locator("#hlkSend, #ctl00_cntFormulaire_btnSend").first.click()
            await page.wait_for_load_state("domcontentloaded", timeout=30000)
            await asyncio.sleep(2)
            return result | {"state": "submitted", "landing": urlsplit(page.url).path}
        except SendError:
            raise
        except Exception as error:
            if clicked_final:
                raise  # the outcome of the final click is unknown: the caller treats it as such
            noise = ("ObtenirImage", "WebParts", "webpart.ajax", "BackgroundHeader", "AccesRapide")
            blocked = sorted(
                p for p in scraper.guard.blocked_paths if not any(n in p for n in noise)
            )
            raise SendError(
                f"Could not prepare the message ({type(error).__name__}); blocked: {blocked[:6]}"
            ) from None
        finally:
            scraper.guard.disarm_send()
            await context.unroute_all(behavior="ignoreErrors")
            await browser.close()


def BeautifulSoupHref(html: str, selector: str) -> str:
    from bs4 import BeautifulSoup

    link = BeautifulSoup(html, "html.parser").select_one(selector)
    if not link or not link.get("href"):
        raise SendError("MIO link not found on the home page")
    return str(link["href"])


async def newest_sent(config: Config, subject: str, known: set[str]) -> dict | None:
    """Read the Sent folder (read-only) and find a message we did not know before."""
    scraper = Scraper(config)
    session = config.root / "session/storage_state.json"
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await new_context(
            browser, config, storage_state=str(session), service_workers="block"
        )
        await context.route("**/*", scraper.guard.route)
        page = await context.new_page()
        try:
            home = await scraper.visit(page, config.base_url + "/intr/")
            mio = urljoin(config.base_url, BeautifulSoupHref(home, SELECTORS["home"]["mio"]))
            rows = await scraper.first_page(page, mio, "SEARCH_FOLDER_MioEnvoye")
        finally:
            await context.unroute_all(behavior="ignoreErrors")
            await browser.close()
    for row in rows:
        if row["id"] not in known and row["subject"].strip() == subject.strip():
            return row
    return None
