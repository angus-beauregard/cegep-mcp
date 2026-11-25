"""Bounded login flow. No credential or page values in errors."""

import asyncio
import json
import os
from pathlib import Path

import pyotp
import yaml
from playwright.async_api import async_playwright

from cegep_mcp.config import Config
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


async def authenticate(config: Config, *, headless: bool = True) -> dict:
    state = config.root / "session" / "storage_state.json"
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.goto(config.base_url + "/Login/Account/Login?ReturnUrl=%2fintr%2f")
            if config.login_mode == "interactive":
                await page.wait_for_url("**/intr/", timeout=180000)
            else:
                secret = credentials()
                selectors = SELECTORS["login"]
                await page.locator(selectors["username"]).fill(secret["username"])
                await page.locator(selectors["password"]).fill(secret["password"])
                await page.locator(selectors["submit"]).click()
                for _ in range(30):
                    if "/intr/" in page.url and "/Login/" not in page.url:
                        break
                    if "/mfa/" in page.url:
                        await page.locator(selectors["totp"]).fill(
                            pyotp.TOTP(secret["totp_secret"]).now()
                        )
                        await page.locator(selectors["validate"]).click()
                        break
                    await asyncio.sleep(0.5)
                await page.wait_for_url("**/intr/", timeout=30000)
            session = await context.storage_state()
            state.write_text(json.dumps(session))
            state.chmod(0o600)
            return {"login_state": "authenticated", "headless": headless}
        except Exception:
            raise RuntimeError(
                "Login did not complete; no automatic retry. Run login interactively."
            ) from None
        finally:
            await browser.close()
