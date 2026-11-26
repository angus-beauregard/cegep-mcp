"""Bounded login flow. No credential or page values in errors."""

import asyncio
import os
from pathlib import Path

import pyotp
import yaml
from playwright.async_api import async_playwright

from cegep_mcp.config import Config
from cegep_mcp.scraper.browser import new_context, remembered_state, save_session
from cegep_mcp.secrets import credentials

DEFAULT_SELECTORS = Path(__file__).parents[1] / "selectors/jac.yaml"


def load_selectors(path: Path | None = None) -> dict:
    """The page selectors and text patterns: data, not code. Set CEGEP_MCP_SELECTORS to a file
    to adapt to another college or language (see docs/ADAPTING.md). Missing sections are named."""
    chosen = path or Path(os.environ.get("CEGEP_MCP_SELECTORS") or DEFAULT_SELECTORS)
    data = yaml.safe_load(chosen.read_text()) or {}
    required = set(yaml.safe_load(DEFAULT_SELECTORS.read_text()))
    missing = sorted(required - set(data))
    if missing:
        raise RuntimeError(f"Selectors file {chosen} is missing sections: {', '.join(missing)}")
    return data


SELECTORS = load_selectors()


def _signed_in(url: str) -> bool:
    return "/intr/" in url and "/Login/" not in url


async def _trust_device(page, selector: str | None) -> None:
    """Ask the portal not to request a code from this device again. Optional: a missing box
    never stops the sign-in."""
    if not selector:
        return
    box = page.locator(selector)
    if await box.count() == 1:
        await box.check(timeout=5000)


async def authenticate(config: Config, *, headless: bool = True) -> dict:
    state = config.root / "session" / "storage_state.json"
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await new_context(browser, config, storage_state=remembered_state(state))
        page = await context.new_page()
        try:
            await page.goto(config.base_url + "/Login/Account/Login?ReturnUrl=%2fintr%2f")
            if config.login_mode == "interactive":
                await page.wait_for_url("**/intr/", timeout=180000)
            elif not _signed_in(page.url):
                secret = credentials()
                selectors = SELECTORS["login"]
                await page.locator(selectors["username"]).fill(secret["username"])
                await page.locator(selectors["password"]).fill(secret["password"])
                await page.locator(selectors["submit"]).click()
                for _ in range(30):
                    if _signed_in(page.url):
                        break
                    if "/mfa/" in page.url:
                        await page.locator(selectors["totp"]).fill(
                            pyotp.TOTP(secret["totp_secret"]).now()
                        )
                        await _trust_device(page, selectors.get("trust_device"))
                        await page.locator(selectors["validate"]).click()
                        break
                    await asyncio.sleep(0.5)
                await page.wait_for_url("**/intr/", timeout=30000)
            await save_session(context, state)
            return {"login_state": "authenticated", "headless": headless}
        except Exception:
            raise RuntimeError(
                "Login did not complete; no automatic retry. Run login interactively."
            ) from None
        finally:
            await browser.close()
