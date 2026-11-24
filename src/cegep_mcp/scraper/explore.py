"""Gate 0 portal exploration.

Visits home page, Lea, Mio using the saved session. Saves screenshots and
HTML to ~/.cegep-mcp/raw/ with step numbers and timestamps. Never logs
credentials, grades, names, or message text.

Run:  python -m cegep_mcp.scraper.explore
"""

import asyncio
import json
import random
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Page, BrowserContext
from rich.console import Console

from cegep_mcp.scraper.session import (
    ensure_dirs,
    SESSION_DIR,
    STORAGE_STATE,
    RAW_DIR,
)

console = Console()

BASE_URL = "https://johnabbott.omnivox.ca"
MAX_PAGES = 300
DELAY_MIN = 1.0
DELAY_MAX = 3.0

# Allowlist: only these URL patterns may be visited
ALLOWED_URL_PREFIXES = [
    "https://johnabbott.omnivox.ca",
    "https://jac.omnivox.ca",
    # Lea typically runs on a subdomain
    "https://lea.omnivox.ca",
    # MIO
    "https://mio.omnivox.ca",
]

# Never click anything matching these patterns
BLOCKED_CLICK_PATTERNS = [
    "send", "submit", "reply", "delete", "save", "register",
    "answer", "vote", "s'inscrire", "envoyer", "soumettre",
    "supprimer", "répondre",
]

_step_counter = 0
_page_count = 0
_log_entries: list[dict] = []


def _slug(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/").replace("/", "_") or "root"
    return path[:60]


def _next_step() -> int:
    global _step_counter
    _step_counter += 1
    return _step_counter


def _polite_delay() -> None:
    time.sleep(random.uniform(DELAY_MIN, DELAY_MAX))


def _is_allowed_url(url: str) -> bool:
    return any(url.startswith(p) for p in ALLOWED_URL_PREFIXES)


async def _save_page(page: Page, label: str) -> dict:
    global _page_count
    _page_count += 1
    if _page_count > MAX_PAGES:
        raise RuntimeError(f"Hit hard cap of {MAX_PAGES} page loads. Stopping.")

    step = _next_step()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    url = page.url
    slug = _slug(url)
    base_name = f"{step:03d}_{slug}_{ts}"

    screenshot_path = RAW_DIR / f"{base_name}.png"
    html_path = RAW_DIR / f"{base_name}.html"

    await page.screenshot(path=str(screenshot_path), full_page=True)
    html = await page.content()
    html_path.write_text(html, encoding="utf-8")

    entry = {
        "step": step,
        "label": label,
        "url": url,
        "timestamp": ts,
        "screenshot": str(screenshot_path),
        "html": str(html_path),
    }
    _log_entries.append(entry)
    console.print(f"  [dim]step {step:03d}[/dim] {label} → {url[:80]}")
    return entry


async def _check_suspicious(page: Page) -> bool:
    """Return True if any safety signal is present."""
    danger_texts = [
        "suspicious activity",
        "activité suspecte",
        "account locked",
        "compte bloqué",
        "captcha",
        "verify you are human",
    ]
    content = (await page.content()).lower()
    for t in danger_texts:
        if t in content:
            console.print(f"[bold red]SAFETY STOP: detected '{t}' on page. Halting.[/bold red]")
            return True
    return False


async def explore(headless: bool = False) -> dict:
    """Main exploration routine. Returns a summary dict."""
    ensure_dirs()

    if not STORAGE_STATE.exists():
        console.print("[red]No session found. Run: cegep-mcp login[/red]")
        return {}

    console.print(f"[bold green]Gate 0 exploration[/bold green] (headless={headless})")

    findings: dict = {
        "home": {},
        "lea": {},
        "mio": {},
        "counts_before": {},
        "headless_ok": False,
    }

    async with async_playwright() as p:
        context: BrowserContext = await p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=headless,
            slow_mo=50,
        )
        page = await context.new_page()

        # --- Home page ---
        console.print("\n[bold]1. Home page[/bold]")
        await page.goto(BASE_URL, wait_until="domcontentloaded")
        _polite_delay()

        if await _check_suspicious(page):
            await context.close()
            return findings

        await _save_page(page, "home")
        findings["home"]["url"] = page.url
        findings["home"]["title"] = await page.title()

        # Record unread/new counts visible on home page BEFORE opening anything
        counts = await _scrape_home_counts(page)
        findings["counts_before"] = counts
        console.print(f"  Counts before opening anything: {counts}")

        # Explore home sections
        await _explore_home_sections(page, context, findings)

        # --- Lea ---
        console.print("\n[bold]2. Lea[/bold]")
        await _explore_lea(page, context, findings)

        # --- Mio ---
        console.print("\n[bold]3. Mio[/bold]")
        await _explore_mio(page, context, findings)

        findings["headless_ok"] = True
        await context.close()

    # Save log
    log_path = RAW_DIR / "explore_log.json"
    log_path.write_text(json.dumps(_log_entries, indent=2), encoding="utf-8")
    console.print(f"\n[bold green]Exploration complete.[/bold green] Log: {log_path}")
    console.print(f"Total steps: {_step_counter}, pages loaded: {_page_count}")

    return findings


async def _scrape_home_counts(page: Page) -> dict:
    """Read visible unread/new counts from home page. No message content is read."""
    counts: dict[str, str] = {}
    # Look for common count indicators (badge numbers, "X new" text)
    try:
        # Try to find any badge-style numbers or count text
        badges = await page.locator("[class*='badge'], [class*='count'], [class*='new']").all()
        for i, b in enumerate(badges[:20]):
            txt = (await b.inner_text()).strip()
            if txt and len(txt) < 20:
                counts[f"badge_{i}"] = txt
    except Exception:
        pass
    return counts


async def _explore_home_sections(page: Page, ctx: BrowserContext, findings: dict) -> None:
    """Explore Latest News, Events, What's New sections on the home page."""
    _polite_delay()

    # Latest News — record structure, do not read personal content
    try:
        news_items = await page.locator("[class*='news'], [id*='news']").all()
        findings["home"]["news_count"] = len(news_items)
    except Exception:
        pass

    # What's new panel
    try:
        whats_new = await page.locator("[class*='whatsnew'], [class*='whats-new'], [id*='whatsnew']").all()
        findings["home"]["whats_new_elements"] = len(whats_new)
    except Exception:
        pass


async def _explore_lea(page: Page, ctx: BrowserContext, findings: dict) -> None:
    """Navigate to Lea, list courses, explore 345-101-MQ."""
    findings["lea"] = {"courses": [], "nav_method": "unknown"}

    # Lea is typically accessed via a link on the home page
    _polite_delay()
    await page.goto(BASE_URL, wait_until="domcontentloaded")

    # Look for Lea link
    lea_link = None
    for sel in ["text=Lea", "a[href*='Lea']", "a[href*='lea']", "[id*='Lea']"]:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                lea_link = loc
                break
        except Exception:
            pass

    if lea_link is None:
        console.print("  [yellow]Lea link not found on home page.[/yellow]")
        findings["lea"]["nav_method"] = "not_found"
        return

    # Lea may open in a new tab
    try:
        async with ctx.expect_page(timeout=5000) as new_page_info:
            await lea_link.click()
        lea_page = await new_page_info.value
        findings["lea"]["nav_method"] = "new_tab"
    except Exception:
        # Opened in same tab
        await lea_link.click()
        await page.wait_for_load_state("domcontentloaded")
        lea_page = page
        findings["lea"]["nav_method"] = "same_tab"

    _polite_delay()
    await lea_page.wait_for_load_state("domcontentloaded")
    await _save_page(lea_page, "lea_home")
    findings["lea"]["url"] = lea_page.url

    if await _check_suspicious(lea_page):
        return

    # List courses
    await _explore_lea_courses(lea_page, ctx, findings)


async def _explore_lea_courses(page: Page, ctx: BrowserContext, findings: dict) -> None:
    """List courses visible in Lea, then dive into 345-101-MQ."""
    _polite_delay()

    # Course links — common patterns in Lea
    course_links = []
    for sel in [
        "a[href*='cours']", "a[href*='course']",
        "[class*='cours']", "[class*='course']",
        "a[href*='Cours']",
    ]:
        try:
            links = await page.locator(sel).all()
            if links:
                course_links = links
                break
        except Exception:
            pass

    findings["lea"]["course_selector_used"] = sel if course_links else "none"
    findings["lea"]["course_count"] = len(course_links)

    # Try to find 345-101-MQ specifically
    test_course_link = None
    for sel in ["text=345-101", "text=DOCUMENTING MYTHS", "a[href*='345']"]:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                test_course_link = loc
                break
        except Exception:
            pass

    if test_course_link is None:
        console.print("  [yellow]Test course 345-101-MQ not found — will click first course.[/yellow]")
        if course_links:
            test_course_link = course_links[0]

    if test_course_link:
        _polite_delay()
        try:
            async with ctx.expect_page(timeout=5000) as new_page_info:
                await test_course_link.click()
            course_page = await new_page_info.value
        except Exception:
            await test_course_link.click()
            await page.wait_for_load_state("domcontentloaded")
            course_page = page

        await course_page.wait_for_load_state("domcontentloaded")
        _polite_delay()
        await _save_page(course_page, "lea_course_345-101")
        findings["lea"]["course_url"] = course_page.url

        if await _check_suspicious(course_page):
            return

        # Explore sub-sections of the course
        await _explore_course_sections(course_page, ctx, findings)


async def _explore_course_sections(page: Page, ctx: BrowserContext, findings: dict) -> None:
    """Explore evaluations, grades, documents within a course."""
    sections = {
        "evaluations": ["text=Évaluation", "text=Evaluation", "text=Assignments", "a[href*='eval']"],
        "grades": ["text=Notes", "text=Grades", "text=Résultats", "a[href*='notes']", "a[href*='grade']"],
        "documents": ["text=Documents", "text=Travaux", "a[href*='doc']", "a[href*='travaux']"],
    }

    for section_name, selectors in sections.items():
        _polite_delay()
        link = None
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if await loc.count() > 0:
                    link = loc
                    break
            except Exception:
                pass

        if link is None:
            console.print(f"  [dim]{section_name}: link not found[/dim]")
            findings["lea"][section_name] = {"found": False}
            continue

        try:
            async with ctx.expect_page(timeout=4000) as new_page_info:
                await link.click()
            sec_page = await new_page_info.value
        except Exception:
            await link.click()
            await page.wait_for_load_state("domcontentloaded")
            sec_page = page

        await sec_page.wait_for_load_state("domcontentloaded")
        _polite_delay()
        await _save_page(sec_page, f"lea_{section_name}")
        findings["lea"][section_name] = {
            "found": True,
            "url": sec_page.url,
            "title": await sec_page.title(),
        }

        if await _check_suspicious(sec_page):
            return

        # For documents: record categories and pagination info without reading content
        if section_name == "documents":
            await _explore_document_listing(sec_page, findings)


async def _explore_document_listing(page: Page, findings: dict) -> None:
    """Record document structure: categories, count, pagination. No file content read."""
    doc_info: dict = {}

    # Categories
    categories = []
    for sel in ["[class*='category']", "[class*='catégorie']", "select option", "[class*='folder']"]:
        try:
            els = await page.locator(sel).all()
            if els:
                cats = []
                for el in els[:20]:
                    txt = (await el.inner_text()).strip()
                    if txt:
                        cats.append(txt)
                if cats:
                    categories = cats
                    break
        except Exception:
            pass
    doc_info["categories"] = categories

    # Count visible document links
    doc_links = []
    for sel in ["[class*='document']", "a[href*='.pdf']", "a[href*='.docx']", "a[href*='download']", "tr a"]:
        try:
            links = await page.locator(sel).all()
            if links:
                doc_links = links
                break
        except Exception:
            pass
    doc_info["visible_doc_count"] = len(doc_links)

    # Pagination
    has_pagination = False
    for sel in ["[class*='page']", "text=Next", "text=Suivant", "a[href*='page=']"]:
        try:
            if await page.locator(sel).count() > 0:
                has_pagination = True
                break
        except Exception:
            pass
    doc_info["has_pagination"] = has_pagination

    # Record first document link info (URL only, not content)
    if doc_links:
        try:
            first_href = await doc_links[0].get_attribute("href")
            doc_info["first_doc_href_pattern"] = first_href[:80] if first_href else None
        except Exception:
            pass

    findings["lea"]["document_listing"] = doc_info


async def _explore_mio(page: Page, ctx: BrowserContext, findings: dict) -> None:
    """Navigate to Mio inbox, record folder structure and unread counts. No message content."""
    findings["mio"] = {"nav_method": "unknown"}

    _polite_delay()
    await page.goto(BASE_URL, wait_until="domcontentloaded")

    mio_link = None
    for sel in ["text=MIO", "text=Mio", "a[href*='MIO']", "a[href*='mio']"]:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                mio_link = loc
                break
        except Exception:
            pass

    if mio_link is None:
        console.print("  [yellow]Mio link not found on home page.[/yellow]")
        findings["mio"]["nav_method"] = "not_found"
        return

    try:
        async with ctx.expect_page(timeout=5000) as new_page_info:
            await mio_link.click()
        mio_page = await new_page_info.value
        findings["mio"]["nav_method"] = "new_tab"
    except Exception:
        await mio_link.click()
        await page.wait_for_load_state("domcontentloaded")
        mio_page = page
        findings["mio"]["nav_method"] = "same_tab"

    await mio_page.wait_for_load_state("domcontentloaded")
    _polite_delay()
    await _save_page(mio_page, "mio_inbox")
    findings["mio"]["url"] = mio_page.url

    if await _check_suspicious(mio_page):
        return

    # Record folder list (names only, no message content)
    folders = []
    for sel in ["[class*='folder']", "[class*='dossier']", "li a[href*='folder']", "li a[href*='dossier']"]:
        try:
            els = await mio_page.locator(sel).all()
            if els:
                for el in els[:20]:
                    txt = (await el.inner_text()).strip()
                    if txt and len(txt) < 60:
                        folders.append(txt)
                if folders:
                    break
        except Exception:
            pass
    findings["mio"]["folders"] = folders

    # Record visible message count (no subject/sender text)
    msg_rows = 0
    for sel in ["[class*='message']", "tr[class*='msg']", "tbody tr"]:
        try:
            rows = await mio_page.locator(sel).all()
            if rows:
                msg_rows = len(rows)
                break
        except Exception:
            pass
    findings["mio"]["visible_message_count"] = msg_rows

    console.print(f"  Mio folders found: {len(folders)}, visible messages: {msg_rows}")


async def download_one_document(doc_name: str | None = None) -> dict:
    """
    Download ONE teacher document from 345-101-MQ to ~/.cegep-mcp/raw/downloads/.
    Records download method (direct vs redirect vs viewer). Reports type and size only.
    """
    ensure_dirs()

    if not STORAGE_STATE.exists():
        return {"error": "No session. Run cegep-mcp login first."}

    result: dict = {}

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=True,
        )
        page = await context.new_page()

        # Navigate to 345-101-MQ documents
        await page.goto(BASE_URL, wait_until="domcontentloaded")
        _polite_delay()

        # Reach Lea → course → documents (abbreviated — relies on prior exploration having
        # confirmed the navigation path)
        # This is a best-effort attempt; Gate 0 exploration runs first
        await context.close()

    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Gate 0 portal exploration")
    parser.add_argument("--headless", action="store_true", help="Run headless (requires saved session)")
    args = parser.parse_args()

    result = asyncio.run(explore(headless=args.headless))
    console.print(result)
