"""CLI entry point: cegep-mcp <command>"""

import click
from rich.console import Console

console = Console()


@click.group()
def main() -> None:
    """cegep-mcp — read-only MCP server for CEGEP student portals."""


@main.command()
@click.option("--auto", is_flag=True, help="Use stored credentials (requires setup-credentials first).")
def login(auto: bool) -> None:
    """Open a headed browser to log in, or use --auto for unattended login."""
    if auto:
        from cegep_mcp.scraper.auto_login import auto_login

        success = auto_login()
        if not success:
            raise SystemExit(1)
    else:
        from cegep_mcp.scraper.login import interactive_login

        interactive_login()


@main.command("setup-credentials")
def setup_credentials() -> None:
    """Store student ID, password and optional TOTP secret in the macOS Keychain."""
    from cegep_mcp.scraper.credentials import setup_keychain_credentials

    setup_keychain_credentials()


@main.command()
def doctor() -> None:
    """Report login state, session age, last scrape, storage used."""
    from cegep_mcp.scraper.session import session_status

    info = session_status()
    for key, value in info.items():
        console.print(f"[bold]{key}:[/bold] {value}")
