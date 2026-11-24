"""Automatic login using credentials stored in the macOS Keychain.

Used when the session has expired and stored credentials are available.
Never logs credential values.
"""

import time

from playwright.sync_api import sync_playwright, Page
from rich.console import Console

from cegep_mcp.scraper.session import ensure_dirs, SESSION_DIR, STORAGE_STATE
from cegep_mcp.scraper.login import _looks_like_home, BASE_URL

console = Console()

# Omnivox login form selectors (best-effort; may need tuning after Gate 0 exploration)
SELECTOR_STUDENT_ID = "input[name*='NoDA'], input[id*='NoDA'], input[name*='username'], input[id*='username'], input[type='text']:first-of-type"
SELECTOR_PASSWORD = "input[type='password']"
SELECTOR_SUBMIT = "button[type='submit'], input[type='submit']"
SELECTOR_TOTP = "input[name*='code'], input[id*='code'], input[name*='totp'], input[placeholder*='code']"

TIMEOUT_S = 60


def _on_totp_page(page: Page) -> bool:
    url = page.url
    return any(frag in url for frag in ["totp", "TOTP", "2fa", "2FA", "mfa", "code", "otp"])


def auto_login() -> bool:
    """
    Log in automatically using Keychain credentials. Returns True on success.
    Never prints credential values.
    """
    from cegep_mcp.scraper.credentials import get_student_id, get_password, generate_totp_code

    student_id = get_student_id()
    password = get_password()

    if not student_id or not password:
        console.print("[yellow]No stored credentials. Run: cegep-mcp setup-credentials[/yellow]")
        return False

    ensure_dirs()
    console.print("[bold green]cegep-mcp auto-login[/bold green] (using stored credentials)")

    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=True,
            slow_mo=100,
        )
        page = browser.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")
        time.sleep(2)

        # Fill student ID
        try:
            page.locator(SELECTOR_STUDENT_ID).first.fill(student_id)
            del student_id
        except Exception as e:
            console.print(f"[red]Could not fill student ID field: {e}[/red]")
            browser.close()
            return False

        # Fill password
        try:
            page.locator(SELECTOR_PASSWORD).first.fill(password)
            del password
        except Exception as e:
            console.print(f"[red]Could not fill password field: {e}[/red]")
            browser.close()
            return False

        # Submit
        try:
            page.locator(SELECTOR_SUBMIT).first.click()
            page.wait_for_load_state("domcontentloaded")
            time.sleep(2)
        except Exception as e:
            console.print(f"[red]Submit failed: {e}[/red]")
            browser.close()
            return False

        # Handle TOTP if needed
        if _on_totp_page(page):
            code = generate_totp_code()
            if not code:
                console.print("[yellow]TOTP page detected but no secret stored. Run: cegep-mcp setup-credentials[/yellow]")
                browser.close()
                return False
            try:
                page.locator(SELECTOR_TOTP).first.fill(code)
                del code
                page.locator(SELECTOR_SUBMIT).first.click()
                page.wait_for_load_state("domcontentloaded")
                time.sleep(2)
            except Exception as e:
                console.print(f"[red]TOTP fill failed: {e}[/red]")
                browser.close()
                return False

        # Verify we reached home
        elapsed = 0
        while elapsed < TIMEOUT_S:
            if _looks_like_home(page):
                break
            time.sleep(2)
            elapsed += 2
        else:
            console.print("[red]Auto-login: did not reach home page. Session may have extra 2FA or login failed.[/red]")
            browser.close()
            return False

        browser.storage_state(path=str(STORAGE_STATE))
        console.print("[bold green]Auto-login succeeded. Session saved.[/bold green]")
        browser.close()
        return True
