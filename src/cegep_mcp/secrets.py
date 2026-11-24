"""Keychain-only credentials; bootstrap input is never logged."""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import keyring
import pyotp

SERVICE = "cegep-mcp"
FIELDS = ("username", "password", "totp_secret")


def import_credentials(path: Path) -> None:
    import keyring.backends.macOS

    if not isinstance(keyring.get_keyring(), keyring.backends.macOS.Keyring):
        raise RuntimeError("macOS Keychain is required; refusing a fallback backend")
    text = path.read_text()
    values = {}
    for line in text.splitlines():
        label, sep, value = line.partition(":")
        if sep:
            label = label.strip().lower()
            if label in ("user", "username", "password", "totp"):
                values[label] = value.strip()
    uri = re.search(r"otpauth://[^\s`]+", text)
    seed = (
        parse_qs(urlparse(uri.group()).query).get("secret", [""])[0]
        if uri
        else values.get("totp", "")
    )
    credentials = dict(
        username=values.get("user", values.get("username", "")),
        password=values.get("password", ""),
        totp_secret=seed,
    )
    if not all(credentials.values()):
        raise ValueError("Missing credential field")
    pyotp.TOTP(seed).now()  # Validate without printing a code.
    for name, value in credentials.items():
        keyring.set_password(SERVICE, name, value)
    if not all(keyring.get_password(SERVICE, name) == value for name, value in credentials.items()):
        raise RuntimeError("Keychain verification failed; bootstrap file retained")
    path.unlink()


def credentials() -> dict[str, str]:
    result = {name: keyring.get_password(SERVICE, name) for name in FIELDS}
    if not all(result.values()):
        raise RuntimeError("Credentials missing from Keychain")
    return {name: value for name, value in result.items() if value is not None}
