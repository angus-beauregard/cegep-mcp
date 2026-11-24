"""Interactive login: opens a headed browser, waits for the user to log in,
then saves the Playwright storage state."""

import time

from playwright.sync_api import sync_playwright, Page
from rich.console import Console

from cegep_mcp.scraper.session import ensure_dirs, SESSION_DIR, STORAGE_STATE

console = Console()

BASE_URL = "https://johnabbott.omnivox.ca"
# Selector that appears only on the authenticated home page
HOME_INDICATOR = "text=My JAC Portal"
# Fallback: the main nav or a known authenticated element
HOME_FALLBACK_SELECTORS = [
    "text=Lea",
    "text=MIO",
    "text=My JAC Portal",
    "[id*='omnivox-home']",
    "text=Latest News",
]
POLL_INTERVAL_S = 2
TIMEOUT_S = 300  # 5 minutes for the user to complete login


def _is_logged_in(page: Page) -> bool:
    for sel in HOME_FALLBACK_SELECTORS:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:
            pass
    return False


def interactive_login() -> None:
    ensure_dirs()

    console.print("[bold green]cegep-mcp login[/bold green]")
    console.print(f"Opening [cyan]{BASE_URL}[/cyan] in a headed browser.")
    console.print("Please log in with your student ID, password and 2FA.")
    console.print("This tool will save your session automatically once you reach the home page.")
    console.print("(Timeout: 5 minutes)\n")

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=False,
            slow_mo=100,
        )
        page = browser.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        elapsed = 0
        while elapsed < TIMEOUT_S:
            time.sleep(POLL_INTERVAL_S)
            elapsed += POLL_INTERVAL_S
            try:
                if _is_logged_in(page):
                    break
            except Exception:
                # Page may be mid-navigation
                pass
        else:
            console.print("[red]Timeout: did not detect logged-in home page within 5 minutes.[/red]")
            browser.close()
            return

        # Save storage state (cookies + localStorage) — do not log its contents
        browser.storage_state(path=str(STORAGE_STATE))
        console.print(f"\n[bold green]Session saved.[/bold green] ({SESSION_DIR})")
        console.print("You can now run the explorer or other scraper commands.")
        browser.close()
