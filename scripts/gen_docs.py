"""Generate the reference docs from the code so they cannot drift.

python scripts/gen_docs.py          # rewrite docs/TOOLS.md and docs/CONFIGURATION.md
python scripts/gen_docs.py --check  # fail if the committed files are out of date (used by tests)
"""

import asyncio
import dataclasses
import re
import sys
import tempfile
from pathlib import Path

from fastmcp import Client

from cegep_mcp import settings
from cegep_mcp.config import Config
from cegep_mcp.mcp.server import create_server

ROOT = Path(__file__).parents[1]

# Every tool must be classified: a new tool fails the docs build until someone decides.
LOCAL_WRITE = {
    "draft_mio_reply": "saves a local draft",
    "draft_mio_message": "saves a local draft",
    "update_draft": "edits a local draft",
    "delete_draft": "deletes a local draft",
    "stage_assignment_file": "saves a file in a local folder (never uploaded)",
    "ack_changes": "stores a read position",
    "save_study_items": "saves a study bundle",
    "update_study_item": "creates a study record version",
    "remove_study_item": "soft-deletes a study record",
    "refresh_now": "starts a read-only refresh",
}
OMNIVOX_WRITE = {"send_draft": "sends a message, only after a human approves it"}

FIELD_HELP = {
    "root": "Data folder. Set with the `CEGEP_MCP_HOME` environment variable, not in the file.",
    "base_url": "Your college's Omnivox address, e.g. `https://yourcollege.omnivox.ca`. Not editable from the dashboard on purpose.",
    "login_mode": "`stored-credentials` signs in automatically; `interactive` expects you to sign in with `cegep-mcp login --interactive`.",
    "mark_as_read": "`allow` opens every message; `avoid` skips unread messages so Omnivox keeps them unread.",
    "max_requests": "Safety cap on page requests in one refresh.",
    "mio_body_days": "Fetch message bodies this many days back. Older messages keep list details only. Empty means all.",
    "mio_details_per_run": "Most message bodies fetched in one refresh (the rest are picked up next time).",
    "mio_max_pages": "Most pages read per message folder.",
    "timezone": "Time zone for quiet hours and calendar times (an IANA name).",
    "semester": "Reserved label for the current semester; not used for filtering yet.",
    "interval_hours": "Hours between scheduled refreshes. Quiet hours (01:30-05:00 local) are skipped.",
    "jitter_minutes": "Each scheduled refresh is delayed by a random 0 to this many minutes, so runs do not fall on a fixed clock.",
    "user_agent": "Browser identification sent to the portal. Empty means the bundled Chrome's own, without the `Headless` label.",
    "max_sends_per_day": "Most messages the assistant may send in a day (after your approval).",
    "send_min_gap_seconds": "Minimum seconds between two sent messages.",
    "retry_backoff": "Seconds to wait before each attempt at loading a page (first is immediate).",
    "search_depth": "`fast`, `balanced` or `thorough`: how many data streams `search` reads.",
    "min_free_bytes": "Refreshes pause when the disk has less free space than this.",
    "events_months_back": "Class-calendar months read before the current month.",
    "events_months_ahead": "Class-calendar months read after the current month.",
}

ENV_HELP = {
    "CEGEP_MCP_HOME": "Data folder (default `~/.cegep-mcp`).",
    "CEGEP_MCP_SECRET_BACKEND": "`keychain` (macOS default) or `file` (encrypted file; the default elsewhere).",  # pragma: allowlist secret
    "CEGEP_MCP_SECRET_KEY_FILE": "Path of the encryption key for the `file` backend (default: inside the data folder; point it elsewhere, e.g. a Docker secret).",  # pragma: allowlist secret
    "CEGEP_MCP_BEARER_TOKEN": "Static token for the HTTP MCP server. HTTP beyond localhost requires either this token or GitHub OAuth. OAuth takes precedence.",
    "CEGEP_MCP_GITHUB_CLIENT_ID": "GitHub OAuth app client ID. Set all four OAuth variables together.",
    "CEGEP_MCP_GITHUB_CLIENT_SECRET": "GitHub OAuth app client secret. Set all four OAuth variables together.",  # pragma: allowlist secret
    "CEGEP_MCP_PUBLIC_URL": "Public HTTPS origin of the HTTP MCP server, e.g. `https://mcp.example.com`. Set all four OAuth variables together.",
    "CEGEP_MCP_GITHUB_ALLOWED_USER": "Single permitted GitHub login, matched case-insensitively on each authenticated request. Set all four OAuth variables together.",
    "CEGEP_MCP_BIND": "Address `serve --http` and `dashboard` listen on (default `127.0.0.1`).",
    "CEGEP_MCP_DASHBOARD_HOSTS": "Extra host names the dashboard answers to, comma separated (needed when you reach it by IP or name).",
    "CEGEP_MCP_SELECTORS": "Path to a selectors file for another college or language (see docs/ADAPTING.md).",
}


def first_sentence(text: str) -> str:
    flat = " ".join((text or "").split())
    match = re.match(r"(.+?[.!?])(\s|$)", flat)
    return (match.group(1) if match else flat).replace("|", "\\|")


async def tool_rows() -> list[tuple[str, str, str, str]]:
    with tempfile.TemporaryDirectory() as tmp:
        async with Client(create_server(Config(root=Path(tmp)))) as client:
            tools = await client.list_tools()
    rows = []
    for tool in sorted(tools, key=lambda t: t.name):
        if tool.name in OMNIVOX_WRITE:
            kind = "**writes to Omnivox**: " + OMNIVOX_WRITE[tool.name]
        elif tool.name in LOCAL_WRITE:
            kind = "local: " + LOCAL_WRITE[tool.name]
        else:
            kind = "read only"
        schema = tool.inputSchema or {}
        required = set(schema.get("required", []))
        args = ", ".join(
            f"`{name}`" if name in required else f"`{name}`?"
            for name in schema.get("properties", {})
        )
        rows.append((tool.name, first_sentence(tool.description or ""), args or "none", kind))
    unknown = [r[0] for r in rows if not r[1]]
    if unknown:
        raise SystemExit(f"Tools without a description: {unknown}")
    return rows


def tools_md(rows) -> str:
    lines = [
        "# MCP tools",
        "",
        "<!-- Generated by scripts/gen_docs.py. Do not edit by hand. -->",
        "",
        "Every response is wrapped as untrusted data and carries `approx_tokens` and a `next_cursor`",
        "when it was truncated (default budget about 2,000 tokens, hard limit 6,000). Arguments",
        "followed by `?` are optional. Nothing in this list can submit an assignment or answer a",
        "survey; the only tool that writes to Omnivox is `send_draft`, and it cannot run without a",
        "human approval.",
        "",
        "| Tool | What it does | Arguments | Effect |",
        "|---|---|---|---|",
    ]
    lines += [f"| `{n}` | {d} | {a} | {k} |" for n, d, a, k in rows]
    return "\n".join(lines) + "\n"


def config_md() -> str:
    editable = set(settings.SCHEMA)
    lines = [
        "# Configuration",
        "",
        "<!-- Generated by scripts/gen_docs.py. Do not edit by hand. -->",
        "",
        "Settings live in `config.yaml` inside the data folder (`~/.cegep-mcp/` by default). Every",
        "key is optional. Changing the file applies to the next refresh or server start. The",
        "dashboard edits the keys marked **dashboard**, with validation.",
        "",
        "```yaml",
        "# ~/.cegep-mcp/config.yaml: only the keys you want to change",
        "base_url: https://yourcollege.omnivox.ca",
        "interval_hours: 6",
        "mark_as_read: avoid",
        "```",
        "",
        "| Key | Default | Meaning |",
        "|---|---|---|",
    ]
    for field in dataclasses.fields(Config):
        if field.name == "root":
            continue
        default = field.default
        shown = (
            "empty"
            if default is None
            else (str(default) if not isinstance(default, str) else f"`{default}`")
        )
        if isinstance(default, int) and not isinstance(default, bool) and default >= 1024**3:
            shown = f"{default // 1024**3} GiB"
        tag = " **dashboard**" if field.name in editable else ""
        lines.append(f"| `{field.name}` | {shown} | {FIELD_HELP[field.name]}{tag} |")
    lines += ["", "## Environment variables", "", "| Variable | Meaning |", "|---|---|"]
    lines += [
        f"| `{name}` | {text} |"
        + (" <!-- pragma: allowlist secret -->" if "SECRET" in name else "")
        for name, text in ENV_HELP.items()
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    rows = asyncio.run(tool_rows())
    outputs = {ROOT / "docs/TOOLS.md": tools_md(rows), ROOT / "docs/CONFIGURATION.md": config_md()}
    stale = [p for p, text in outputs.items() if not p.exists() or p.read_text() != text]
    if "--check" in sys.argv:
        for path in stale:
            print(f"out of date: {path.relative_to(ROOT)} (run python scripts/gen_docs.py)")
        return 1 if stale else 0
    for path, text in outputs.items():
        path.write_text(text)
    print("wrote", ", ".join(str(p.relative_to(ROOT)) for p in outputs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
