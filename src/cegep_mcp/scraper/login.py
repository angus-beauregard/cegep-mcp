"""Interactive login: opens a headed browser, waits for the user to log in,
then saves the Playwright storage state."""

import time

from playwright.sync_api import sync_playwright, Page
from rich.console import Console

from cegep_mcp.scraper.session import ensure_dirs, SESSION_DIR, STORAGE_STATE

console = Console()

BASE_URL = "https://johnabbott.omnivox.ca"

# URL fragments that appear only on login / auth pages — while these are present we are NOT logged in
LOGIN_URL_FRAGMENTS = [
    "/Login",
    "/login",
    "/Connexion",
    "/connexion",
    "/auth",
    "/Auth",
    "ReturnUrl",
    "returnUrl",
]

# URL fragments that appear on the authenticated home page
HOME_URL_FRAGMENTS = [
    "/intr/",
    "/Intr/",
    "/Module/Accueil",
    "/module/accueil",
    "/portail",
    "/Portail",
    "/home",
    "/Home",
    "/omnivox",
]

POLL_INTERVAL_S = 2
MIN_WAIT_S = 5      # always wait at least this long before first login check
TIMEOUT_S = 300     # 5 minutes for the user to complete login


def _looks_like_home(page: Page) -> bool:
    url = page.url
    # Must be on the right domain
    if "johnabbott.omnivox.ca" not in url and "omnivox.ca" not in url:
        return False
    # Must not be a login/auth URL
    for frag in LOGIN_URL_FRAGMENTS:
        if frag in url:
            return False
    # Must have moved past the bare root (the portal home has a path)
    if url.rstrip("/") == BASE_URL.rstrip("/"):
        return False
    # Optionally: must contain a known home-page fragment
    for frag in HOME_URL_FRAGMENTS:
        if frag in url:
            return True
    # Fallback: not on login page and has navigated somewhere
    return len(url) > len(BASE_URL) + 5


def interactive_login() -> None:
    ensure_dirs()

    console.print("[bold green]cegep-mcp login[/bold green]")
    console.print(f"Opening [cyan]{BASE_URL}[/cyan] in a headed browser.")
    console.print("Please log in with your student ID, password and 2FA in the window that appears.")
    console.print("This tool will save your session automatically once it detects the home page.")
    console.print("(Timeout: 5 minutes)\n")

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=False,
            slow_mo=50,
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = browser.new_page()
        page.bring_to_front()
        page.goto(BASE_URL, wait_until="domcontentloaded")
        page.bring_to_front()

        console.print("Browser window opened — please log in there now.\n")

        # Mandatory minimum wait before we start checking
        time.sleep(MIN_WAIT_S)

        elapsed = MIN_WAIT_S
        while elapsed < TIMEOUT_S:
            time.sleep(POLL_INTERVAL_S)
            elapsed += POLL_INTERVAL_S
            try:
                if _looks_like_home(page):
                    # Extra pause to let the page finish loading
                    time.sleep(2)
                    break
            except Exception:
                pass
        else:
            console.print("[red]Timeout: did not detect logged-in home page within 5 minutes.[/red]")
            browser.close()
            return

        # Save storage state — do not log contents
        browser.storage_state(path=str(STORAGE_STATE))
        console.print(f"\n[bold green]Session saved.[/bold green] ({SESSION_DIR})")
        console.print("You can now run the explorer or other scraper commands.")

        # Keep window open briefly so the user can see it was detected
        time.sleep(2)
        browser.close()
