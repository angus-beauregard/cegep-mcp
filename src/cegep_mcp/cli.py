"""CLI entry point: cegep-mcp <command>"""

import click
from rich.console import Console

console = Console()


@click.group()
def main() -> None:
    """cegep-mcp — read-only MCP server for CEGEP student portals."""


@main.command()
def login() -> None:
    """Open a headed browser. Log in yourself, then this tool saves the session."""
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
