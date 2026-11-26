"""How the browser presents itself to the portal, and how its session is kept on disk."""

import json
import re
from pathlib import Path


async def new_context(browser, config, **options):
    """A context identifying as the same Chrome on the same OS, without the "Headless" label
    that otherwise shows up in the portal's sign-in notices."""
    cdp = await browser.new_browser_cdp_session()
    version = await cdp.send("Browser.getVersion")
    await cdp.detach()
    agent = config.user_agent or version["userAgent"].replace("HeadlessChrome", "Chrome")
    major = re.search(r"/(\d+)\.", version["product"])
    headers = {}
    if major:
        number = major.group(1)
        headers["sec-ch-ua"] = f'"Chromium";v="{number}", "Not/A)Brand";v="8"'
    return await browser.new_context(user_agent=agent, extra_http_headers=headers, **options)


def remembered_state(path: Path) -> dict | None:
    """The long-lived part of the saved session (such as the trusted-device cookie), used to
    sign in again as the same device. Cookies that end with the browser session are dropped."""
    try:
        saved = json.loads(path.read_text())
        cookies = [c for c in saved.get("cookies", []) if c.get("expires", -1) > 0]
        return {"cookies": cookies, "origins": saved.get("origins", [])}
    except (OSError, ValueError, AttributeError):
        return None


async def save_session(context, path: Path) -> None:
    """Replace the saved session atomically, readable by the owner only."""
    state = await context.storage_state()
    temporary = path.with_suffix(".tmp")
    temporary.touch(mode=0o600)
    temporary.write_text(json.dumps(state))
    temporary.chmod(0o600)
    temporary.replace(path)
