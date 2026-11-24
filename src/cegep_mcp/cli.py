"""Local command-line entry points."""

import asyncio
import json

import typer

from cegep_mcp.config import Config
from cegep_mcp.scraper.login import authenticate

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


@app.command()
def setup():
    """Prepare private local storage and connect this server to Claude Desktop."""
    import json
    import shutil
    from pathlib import Path

    config = Config.load()
    executable = shutil.which("cegep-mcp")
    if not executable:
        raise typer.BadParameter("Install the cegep-mcp command first (see README quick setup).")
    claude_config = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    claude_config.parent.mkdir(parents=True, exist_ok=True)
    if claude_config.exists():
        try:
            data = json.loads(claude_config.read_text())
        except (json.JSONDecodeError, OSError):
            raise typer.BadParameter(
                "Claude config is not valid JSON; fix it before setup."
            ) from None
    else:
        data = {}
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise typer.BadParameter("Claude config mcpServers must be a JSON object.")
    servers["cegep-mcp"] = {"command": executable, "args": ["serve"]}
    temporary = claude_config.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.chmod(0o600)
    temporary.replace(claude_config)
    typer.echo("Private data directory prepared: " + str(config.root))
    typer.echo("Claude Desktop configured. Restart Claude Desktop to load the local MCP server.")
    typer.echo(
        "Next: run `cegep-mcp login --interactive` for first login, then `cegep-mcp scrape`."
    )


@app.command()
def login(interactive: bool = False):
    config = Config.load()
    if interactive:
        from dataclasses import replace

        config = replace(config, login_mode="interactive")
    typer.echo(json.dumps(asyncio.run(authenticate(config, headless=not interactive))))


@app.command()
def scrape(scope: str = "all"):
    from cegep_mcp.scraper.runner import run_scrape

    typer.echo(json.dumps(asyncio.run(run_scrape(Config.load(), scope))))


@app.command()
def reprocess(only_unsupported: bool = True):
    """Re-convert stored originals with the current converters; nothing is downloaded."""
    from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
    from cegep_mcp.documents import Documents

    config = Config.load()
    index = SQLiteIndex(config.root / "index.sqlite3")
    docs = Documents(LocalBlobs(config.root / "data"), index)
    done = 0
    for record in index.list("documents", kind="file"):
        if only_unsupported and record.get("converted_state") != "unsupported":
            continue
        docs.reprocess(record["id"])
        done += 1
    typer.echo(f"Reprocessed {done} documents.")


@app.command("rebuild-library")
def rebuild_library():
    """Regenerate the browsable library folder from the index (originals are untouched)."""
    from cegep_mcp import library
    from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex

    config = Config.load()
    index = SQLiteIndex(config.root / "index.sqlite3")
    everything = index.list("documents", include_removed=True)
    removed = [d for d in everything if d.get("record_state") == "removed"]
    active = [d for d in everything if d.get("record_state") != "removed"]
    count = library.rebuild(LocalBlobs(config.root / "data"), active, removed)
    typer.echo(f"Library rebuilt: {count} entries.")


@app.command("rebuild-derived")
def rebuild_derived():
    """Recompute outline items, tags and the cross-stream search table from stored data."""
    from cegep_mcp import outline
    from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex

    config = Config.load()
    index = SQLiteIndex(config.root / "index.sqlite3")
    found = outline.refresh(index, LocalBlobs(config.root / "data"))
    typer.echo(json.dumps({"outline_items": found} | index.rebuild_derived()))


@app.command()
def dashboard(port: int = 8766, open_browser: bool = True):
    """Run the local dashboard (localhost only) and print its private link."""
    import webbrowser

    import uvicorn

    from cegep_mcp.dashboard import create_dashboard, token_for

    config = Config.load()
    url = f"http://127.0.0.1:{port}/?token={token_for(config.root)}"
    typer.echo("Dashboard: " + url)
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_dashboard(config, port), host="127.0.0.1", port=port, log_level="warning")


@app.command("credentials-set")
def credentials_set():
    """Store the college login in the macOS Keychain (input is hidden, never printed)."""
    import getpass

    import keyring
    import pyotp

    from cegep_mcp.secrets import SERVICE

    username = typer.prompt("Student number")
    password = getpass.getpass("Password: ")
    seed = getpass.getpass("Authenticator setup key (the long text, or an otpauth:// link): ")
    if seed.startswith("otpauth://"):
        from urllib.parse import parse_qs, urlparse

        seed = parse_qs(urlparse(seed).query).get("secret", [""])[0]
    pyotp.TOTP(seed).now()  # validates the key without showing a code
    for name, value in (("username", username), ("password", password), ("totp_secret", seed)):
        keyring.set_password(SERVICE, name, value)
    typer.echo("Stored in the Keychain. Run `cegep-mcp login` next.")


@app.command()
def drafts(draft_id: str | None = None, copy: bool = False):
    """List local drafts, or show one (add --copy to put its body on the clipboard)."""
    import subprocess

    from cegep_mcp.adapters.local.storage import SQLiteIndex

    index = SQLiteIndex(Config.load().root / "index.sqlite3")
    if draft_id is None:
        for row in index.list("drafts"):
            typer.echo(f"{row['id']}  to={row.get('to')}  {row.get('subject')}")
        return
    draft = index.get("drafts", draft_id)
    typer.echo(f"To: {draft.get('to')}\nSubject: {draft.get('subject')}\n\n{draft['body']}")
    if copy:
        subprocess.run(["pbcopy"], input=draft["body"].encode(), check=True)
        typer.echo("\n(body copied to the clipboard; paste it into Omnivox yourself)")


@app.command()
def serve(http: bool = False, port: int = 8765):
    from cegep_mcp.mcp.server import create_server

    server = create_server(Config.load())
    if http:
        server.run(transport="http", host="127.0.0.1", port=port)
    else:
        server.run()


@app.command()
def doctor():
    from cegep_mcp.adapters.local.storage import SQLiteIndex

    config = Config.load()
    index = SQLiteIndex(config.root / "index.sqlite3")
    typer.echo(
        json.dumps(
            {
                "status": index.list("status"),
                "trial": "pending",
                "session_saved": (config.root / "session/storage_state.json").exists(),
            }
        )
    )


@app.command("export-calendar")
def export_calendar(output: str, feed: str = "academic"):
    from pathlib import Path

    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.calendar.feed import FEEDS, build_calendar

    config = Config.load()
    if feed not in FEEDS:
        raise typer.BadParameter("Choose academic or campus.", param_hint="--feed")
    Path(output).write_bytes(
        build_calendar(SQLiteIndex(config.root / "index.sqlite3"), feed, config.timezone)
    )
    Path(output).chmod(0o600)
    typer.echo("Calendar exported locally.")


@app.command()
def purge():
    """Delete the application's private data and Keychain entries."""
    import shutil

    import keyring

    from cegep_mcp.secrets import FIELDS, SERVICE

    config = Config.load()
    for field in FIELDS:
        try:
            keyring.delete_password(SERVICE, field)
        except keyring.errors.PasswordDeleteError:
            pass
    shutil.rmtree(config.root)
    typer.echo("Local application data and stored credentials removed.")


@app.command()
def schedule():
    from cegep_mcp.jobs.scheduler import run_scheduler

    asyncio.run(run_scheduler(Config.load()))


@app.command("rotate-calendar-token")
def rotate_calendar_token():
    import secrets

    config = Config.load()
    path = config.root / "calendar-token"
    path.write_text(secrets.token_urlsafe(32))
    path.chmod(0o600)
    typer.echo(
        "Calendar token rotated. The private token file is in the application data directory."
    )


@app.command()
def record(input_path: str, output_path: str):
    """Scrub a private captured HTML file into a synthetic structural fixture."""
    from pathlib import Path

    from cegep_mcp.scraper.record import scrub

    source = Path(input_path).resolve()
    config = Config.load()
    if not source.is_relative_to(config.root / "raw"):
        raise typer.BadParameter("Input must be in the private raw capture directory")
    Path(output_path).write_text(scrub(source.read_text()))
    typer.echo(
        "Synthetic structure exported; all source text and identifying attributes discarded."
    )


if __name__ == "__main__":
    app()
