"""Store and retrieve credentials from the macOS Keychain via keyring.
NEVER log, print or return raw credential values."""

import getpass
import sys

from rich.console import Console

console = Console()

KEYRING_SERVICE = "cegep-mcp"
KEY_STUDENT_ID = "student_id"
KEY_PASSWORD = "password"  # pragma: allowlist secret
KEY_TOTP_SECRET = "totp_secret"  # pragma: allowlist secret


def setup_keychain_credentials() -> None:
    """Prompt for credentials and save to macOS Keychain. No values are logged."""
    try:
        import keyring
    except ImportError:
        console.print("[red]keyring is not installed. Run: pip install keyring[/red]")
        sys.exit(1)

    console.print("[bold green]cegep-mcp setup-credentials[/bold green]")
    console.print("Values are stored in the macOS Keychain and never written to disk.\n")

    student_id = getpass.getpass("Student ID: ")
    password = getpass.getpass("Password: ")
    totp_secret = getpass.getpass("TOTP secret (leave blank to skip): ")

    keyring.set_password(KEYRING_SERVICE, KEY_STUDENT_ID, student_id)
    keyring.set_password(KEYRING_SERVICE, KEY_PASSWORD, password)
    if totp_secret:
        keyring.set_password(KEYRING_SERVICE, KEY_TOTP_SECRET, totp_secret)

    # Clear local variables immediately
    del student_id, password, totp_secret

    console.print("[bold green]Credentials stored in Keychain.[/bold green]")
    console.print("Run [cyan]cegep-mcp login[/cyan] to open a browser session.")


def get_student_id() -> str | None:
    """Load student ID from Keychain at runtime. Never logged."""
    import keyring
    return keyring.get_password(KEYRING_SERVICE, KEY_STUDENT_ID)


def get_password() -> str | None:
    """Load password from Keychain at runtime. Never logged."""
    import keyring
    return keyring.get_password(KEYRING_SERVICE, KEY_PASSWORD)


def get_totp_secret() -> str | None:
    """Load TOTP secret from Keychain at runtime. Never logged."""
    import keyring
    return keyring.get_password(KEYRING_SERVICE, KEY_TOTP_SECRET)


def generate_totp_code() -> str | None:
    """Generate a current TOTP code from the stored secret. Code itself is not logged."""
    secret = get_totp_secret()
    if not secret:
        return None
    import pyotp
    return pyotp.TOTP(secret).now()
