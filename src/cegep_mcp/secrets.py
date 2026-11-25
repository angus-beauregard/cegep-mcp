"""Credential storage: macOS Keychain when available, otherwise an encrypted file.

The file backend (for Linux, e.g. a Raspberry Pi) encrypts with Fernet. The key lives in a
separate owner-only file (or a mounted secret, CEGEP_MCP_SECRET_KEY_FILE), so a copy of the data
folder alone does not reveal the login. Honest limit: anyone who can read both files as the
same user can decrypt, exactly as with any unattended login."""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pyotp
from cryptography.fernet import Fernet, InvalidToken

SERVICE = "cegep-mcp"
FIELDS = ("username", "password", "totp_secret")


def default_root() -> Path:
    return Path(os.environ.get("CEGEP_MCP_HOME", "~/.cegep-mcp")).expanduser()


class KeychainStore:
    name = "keychain"

    def get(self, field: str) -> str | None:
        import keyring

        return keyring.get_password(SERVICE, field)

    def set_all(self, values: dict[str, str]) -> None:
        import keyring

        for field, value in values.items():
            keyring.set_password(SERVICE, field, value)

    def delete_all(self) -> None:
        import keyring

        for field in FIELDS:
            try:
                keyring.delete_password(SERVICE, field)
            except keyring.errors.PasswordDeleteError:
                pass


class FileStore:
    name = "file"

    def __init__(self, root: Path | None = None):
        self.root = (root or default_root()) / "secrets"
        key_file = os.environ.get("CEGEP_MCP_SECRET_KEY_FILE")
        self.key_path = Path(key_file) if key_file else self.root / "key"
        self.data_path = self.root / "credentials.enc"

    def _key(self, create: bool) -> bytes:
        if self.key_path.exists():
            return self.key_path.read_bytes().strip()
        if not create:
            raise RuntimeError("Credentials missing: no secret key file")
        self.key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.key_path.write_bytes(Fernet.generate_key())
        self.key_path.chmod(0o600)
        return self.key_path.read_bytes().strip()

    def _load(self) -> dict[str, str]:
        if not self.data_path.exists():
            return {}
        try:
            plain = Fernet(self._key(False)).decrypt(self.data_path.read_bytes())
        except (InvalidToken, ValueError):
            raise RuntimeError("Credential file cannot be decrypted with the current key") from None
        return json.loads(plain)

    def get(self, field: str) -> str | None:
        return self._load().get(field)

    def set_all(self, values: dict[str, str]) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        token = Fernet(self._key(True)).encrypt(json.dumps(values).encode())
        temporary = self.data_path.with_suffix(".tmp")
        temporary.write_bytes(token)
        temporary.chmod(0o600)
        temporary.replace(self.data_path)

    def delete_all(self) -> None:
        self.data_path.unlink(missing_ok=True)
        if "CEGEP_MCP_SECRET_KEY_FILE" not in os.environ:
            self.key_path.unlink(missing_ok=True)


def store():
    choice = os.environ.get("CEGEP_MCP_SECRET_BACKEND")
    if choice == "file":
        return FileStore()
    if choice == "keychain" or sys.platform == "darwin":
        return KeychainStore()
    return FileStore()


def normalize_seed(raw: str) -> str:
    """Accept a bare key, one with spaces/dashes, or an otpauth:// link; reject anything else
    with a message a person can act on (never echoing the value)."""
    seed = raw.strip()
    if seed.lower().startswith("otpauth://"):
        seed = parse_qs(urlparse(seed).query).get("secret", [""])[0]
    seed = re.sub(r"[\s-]", "", seed).upper()
    try:
        pyotp.TOTP(seed).now()  # validates without showing a code
    except Exception:
        raise ValueError(
            "That authenticator key is not valid. It is the long setup key (letters A-Z and "
            "digits 2-7, at least 16 characters) shown when you enrolled the authenticator, or "
            "the otpauth:// link behind its QR code."
        ) from None
    return seed


def store_credentials(values: dict[str, str]) -> None:
    if not all(values.get(name) for name in FIELDS):
        raise ValueError("Missing credential field")
    values = dict(values, totp_secret=normalize_seed(values["totp_secret"]))
    backend = store()
    backend.set_all({name: values[name] for name in FIELDS})
    if not all(backend.get(name) == values[name] for name in FIELDS):
        raise RuntimeError("Credential storage verification failed")


def import_credentials(path: Path) -> None:
    """One-time import from a plain-text bootstrap file, which is deleted afterwards."""
    text = path.read_text()
    values = {}
    for line in text.splitlines():
        label, sep, value = line.partition(":")
        if sep and label.strip().lower() in ("user", "username", "password", "totp"):
            values[label.strip().lower()] = value.strip()
    uri = re.search(r"otpauth://[^\s`]+", text)
    seed = (
        parse_qs(urlparse(uri.group()).query).get("secret", [""])[0]
        if uri
        else values.get("totp", "")
    )
    store_credentials(
        {
            "username": values.get("user", values.get("username", "")),
            "password": values.get("password", ""),
            "totp_secret": seed,
        }
    )
    path.unlink()


def credentials() -> dict[str, str]:
    backend = store()
    result = {name: backend.get(name) for name in FIELDS}
    if not all(result.values()):
        raise RuntimeError("Credentials missing from the secret store")
    return {name: value for name, value in result.items() if value is not None}


def has_credentials() -> bool:
    """True when a login is stored (without reading its value into the caller)."""
    try:
        credentials()
        return True
    except Exception:
        return False
