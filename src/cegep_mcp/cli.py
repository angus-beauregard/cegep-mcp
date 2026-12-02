"""Local command-line entry points."""

import asyncio
import json

import typer

from cegep_mcp.config import Config
from cegep_mcp.scraper.login import authenticate

LOOPBACK = ("127.0.0.1", "localhost", "::1")
app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


def _version(show: bool) -> None:
    if show:
        from importlib.metadata import version

        typer.echo(version("cegep-mcp"))
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", help="Show the version and exit.", callback=_version, is_eager=True
    ),
):
    """Unofficial, local-first MCP server for your own Omnivox student account."""


@app.command()
def setup():
    """Prepare private local storage and connect this server to Claude Desktop (macOS)."""
    import json
    import shutil
    import sys
    from pathlib import Path

    if sys.platform != "darwin":
        raise typer.BadParameter(
            "Automatic Claude Desktop setup is macOS-only. See docs/CONNECTING.md for the "
            "configuration to add by hand."
        )
    config = Config.load()
    beside = Path(sys.executable).with_name("cegep-mcp")  # the command next to this Python
    executable = str(beside) if beside.exists() else shutil.which("cegep-mcp")
    if not executable:
        raise typer.BadParameter("Could not find the cegep-mcp command; see docs/install/macos.md.")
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


@app.command("install-browser")
def install_browser(
    with_deps: bool = typer.Option(
        False, help="Also install the system libraries Chromium needs (Linux; needs root)."
    ),
):
    """Download the private headless Chromium used for refreshes (about 100 MB, once)."""
    import subprocess
    import sys
    from ctypes.util import find_library

    if sys.platform.startswith("linux") and find_library("atomic") is None:
        typer.echo(
            "Missing system library libatomic (needed by the browser installer).\n"
            "Install it first, e.g. on Debian/Ubuntu/Raspberry Pi OS:  sudo apt install libatomic1",
            err=True,
        )
        raise typer.Exit(1)
    command = [sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"]
    if with_deps:
        command.insert(4, "--with-deps")
    subprocess.run(command, check=True)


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
def dashboard(port: int = 8766, open_browser: bool = True, host: str | None = None):
    """Run the dashboard and print its private link. Localhost unless a host is given; extra
    Host names it should answer to go in CEGEP_MCP_DASHBOARD_HOSTS (comma separated)."""
    import os
    import webbrowser

    import uvicorn

    from cegep_mcp.dashboard import create_dashboard, token_for

    host = host or os.environ.get("CEGEP_MCP_BIND", "127.0.0.1")
    config = Config.load()
    extra = [h for h in os.environ.get("CEGEP_MCP_DASHBOARD_HOSTS", "").split(",") if h]
    url = f"http://{extra[0] if extra else '127.0.0.1'}:{port}/?token={token_for(config.root)}"
    typer.echo("Dashboard: " + url)
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_dashboard(config, port, extra), host=host, port=port, log_level="warning")


@app.command("credentials-set")
def credentials_set():
    """Store the college login (Keychain on macOS, encrypted file on Linux); input is hidden."""
    import getpass

    from cegep_mcp.secrets import has_credentials, store, store_credentials

    if has_credentials():
        typer.confirm("A login is already stored. Replace it?", abort=True)
    username = typer.prompt("Student number")
    password = getpass.getpass("Password: ")
    seed = getpass.getpass("Authenticator setup key (the long text, or an otpauth:// link): ")
    try:
        store_credentials({"username": username, "password": password, "totp_secret": seed})
    except ValueError as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(f"Stored ({store().name} backend). Run `cegep-mcp login` next.")


@app.command("credentials-export")
def credentials_export():
    """Print the stored login as JSON for a pipe into `credentials-import` on another machine."""
    import sys

    from cegep_mcp.secrets import credentials

    if sys.stdout.isatty():
        raise typer.BadParameter("Refusing to print secrets to a terminal; pipe the output.")
    typer.echo(json.dumps(credentials()))


@app.command("credentials-import")
def credentials_import(
    replace: bool = typer.Option(
        False, "--replace", help="Overwrite a login that is already stored."
    ),
):
    """Read the login as JSON from stdin (see credentials-export) and store it."""
    import sys

    from cegep_mcp.secrets import FIELDS, has_credentials, store, store_credentials

    if has_credentials() and not replace:
        raise typer.BadParameter(
            "A login is already stored; nothing was changed. Use --replace to overwrite it."
        )

    try:
        values = json.loads(sys.stdin.read())
        store_credentials({name: values.get(name, "") for name in FIELDS})
    except (ValueError, AttributeError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(f"Stored ({store().name} backend).")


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
def study_import(simulate: bool = False):
    """Exercise a JSON study bundle from stdin with --simulate and a disposable index."""
    import sys
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from cegep_mcp import study
    from cegep_mcp.adapters.local.storage import SQLiteIndex
    from cegep_mcp.core.budget import envelope

    if not simulate:
        raise typer.BadParameter("Use --simulate to test a bundle in a disposable local index.")
    try:
        bundle = json.load(sys.stdin)
    except ValueError:
        raise typer.BadParameter("Provide a valid JSON study bundle on stdin.") from None
    if (
        not isinstance(bundle, dict)
        or "items" not in bundle
        or bundle.keys() - {"items", "session"}
    ):
        raise typer.BadParameter("Provide a JSON object with items and an optional session.")
    with TemporaryDirectory() as folder:
        index = SQLiteIndex(Path(folder) / "index.sqlite3")
        try:
            results = envelope(study.save(index, bundle["items"], bundle.get("session")))
        except ValueError as error:
            raise typer.BadParameter(str(error)) from None
        finally:
            index.db.close()
    typer.echo(json.dumps(results, ensure_ascii=False))


@app.command()
def serve(http: bool = False, port: int = 8765, host: str | None = None):
    """Run MCP over stdio or HTTP. HTTP beyond localhost requires authentication."""
    import os

    from cegep_mcp.mcp.auth import AuthConfigError, SingleUserGitHubProvider
    from cegep_mcp.mcp.server import create_server

    host = host or os.environ.get("CEGEP_MCP_BIND", "127.0.0.1")
    try:
        server = create_server(Config.load())
    except AuthConfigError as exc:
        raise typer.BadParameter(str(exc)) from None
    if http and host not in LOOPBACK and server.auth is None:
        raise typer.BadParameter(
            "Binding beyond localhost requires CEGEP_MCP_BEARER_TOKEN or GitHub OAuth."
        )
    if http:
        # Callback URLs carry authorization codes in the query string.
        if isinstance(server.auth, SingleUserGitHubProvider):
            base_url = server.auth.base_url
            assert base_url is not None and base_url.host is not None
            server.run(
                transport="http",
                host=host,
                port=port,
                allowed_hosts=[base_url.host],
                allowed_origins=[str(base_url)],
                uvicorn_config={"access_log": False},
            )
        else:
            server.run(transport="http", host=host, port=port)
    else:
        server.run()


@app.command()
def doctor(as_json: bool = False):
    """Plain-words health report. Safe to paste into a GitHub issue (no private data)."""
    from cegep_mcp import health

    result = health.report(Config.load())
    if as_json:
        typer.echo(json.dumps(result))
    else:
        typer.echo("\n".join(result["lines"]))
    raise typer.Exit(0 if result["ok"] else 1)


@app.command("scheduled-scrape")
def scheduled_scrape():
    """One scheduled refresh (quiet hours and broken-scraper pause apply). Used by launchd."""
    from cegep_mcp.jobs.scheduler import scheduled_scrape as run

    asyncio.run(run(Config.load()))


@app.command("schedule-install")
def schedule_install():
    """Write the macOS launchd job that refreshes every few hours. Prints how to start it."""
    import shutil

    from cegep_mcp import health

    config = Config.load()
    executable = shutil.which("cegep-mcp")
    if not executable:
        raise typer.BadParameter("Install the cegep-mcp command first (see README).")
    health.PLIST.parent.mkdir(parents=True, exist_ok=True)
    health.PLIST.write_text(health.launchd_plist(executable, config.interval_hours))
    health.PLIST.chmod(0o644)
    typer.echo(f"Wrote {health.PLIST}")
    typer.echo(f"Start it with: launchctl bootstrap gui/$(id -u) {health.PLIST}")
    typer.echo("Stop it with:  cegep-mcp schedule-remove")


@app.command("schedule-remove")
def schedule_remove():
    import subprocess

    from cegep_mcp import health

    subprocess.run(
        ["launchctl", "bootout", f"gui/{__import__('os').getuid()}", str(health.PLIST)], check=False
    )
    health.PLIST.unlink(missing_ok=True)
    typer.echo("Schedule removed.")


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

    from cegep_mcp.secrets import store

    config = Config.load()
    store().delete_all()
    # Empty the folder, then remove it if we can: a Docker volume's mount point cannot be removed.
    for child in config.root.iterdir():
        shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
    try:
        config.root.rmdir()
    except OSError:
        pass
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
