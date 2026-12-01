"""Authentication for the HTTP MCP server."""

import base64
import hmac
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from fastmcp.server.auth import AccessToken, AuthProvider
from fastmcp.server.auth.providers.github import GitHubProvider
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from key_value.aio.stores.filetree import FileTreeStore
from key_value.aio.wrappers.encryption import FernetEncryptionWrapper

GITHUB_ENV = (
    "CEGEP_MCP_GITHUB_CLIENT_ID",
    "CEGEP_MCP_GITHUB_CLIENT_SECRET",
    "CEGEP_MCP_PUBLIC_URL",
    "CEGEP_MCP_GITHUB_ALLOWED_USER",
)


class AuthConfigError(ValueError):
    """The MCP authentication environment is invalid."""


class SingleUserGitHubProvider(GitHubProvider):
    def __init__(self, *, allowed_user: str, **kwargs):
        super().__init__(**kwargs)
        self.allowed_user = allowed_user.casefold()

    async def load_access_token(self, token: str) -> AccessToken | None:
        verified = await super().load_access_token(token)
        if not isinstance(verified, AccessToken):
            return None
        login = (verified.claims or {}).get("login")
        if isinstance(login, str) and login.casefold() == self.allowed_user:
            return verified
        return None


def _key_material(root: Path) -> bytes:
    mounted_key = os.environ.get("CEGEP_MCP_SECRET_KEY_FILE")
    key_path = Path(mounted_key) if mounted_key else root / "secrets" / "oauth.key"
    if not mounted_key and not key_path.exists():
        key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with NamedTemporaryFile(dir=key_path.parent) as temporary:
            temporary.write(Fernet.generate_key())
            temporary.flush()
            try:
                os.link(temporary.name, key_path)
            except FileExistsError:
                pass  # Another process already created the complete key.
    try:
        key = key_path.read_bytes().strip()
        Fernet(key)
    except (OSError, ValueError):
        key_source = "CEGEP_MCP_SECRET_KEY_FILE" if mounted_key else "secrets/oauth.key"
        raise AuthConfigError(f"Cannot use {key_source} for GitHub OAuth.") from None
    return key


def create_auth(root: Path) -> AuthProvider | None:
    values = [os.environ.get(name, "").strip() for name in GITHUB_ENV]
    if not any(values):
        token = os.environ.get("CEGEP_MCP_BEARER_TOKEN")
        if token:
            return StaticTokenVerifier(tokens={token: {"client_id": "local-student", "scopes": []}})
        return None

    missing = [name for name, value in zip(GITHUB_ENV, values, strict=True) if not value]
    if missing:
        raise AuthConfigError(
            "GitHub OAuth requires all four settings. Missing: " + ", ".join(missing)
        )

    client_id, client_secret, public_url, allowed_user = values
    try:
        url = urlsplit(public_url)
        valid = (
            url.scheme == "https"
            and url.hostname
            and url.username is None
            and url.path in ("", "/")
            and "?" not in public_url
            and "#" not in public_url
            and not any(char.isspace() for char in public_url)
            and (url.port is None or url.port > 0)
        )
    except ValueError:
        valid = False
    if not valid:
        raise AuthConfigError(
            "CEGEP_MCP_PUBLIC_URL must be an HTTPS origin, such as https://mcp.example.com."
        )

    key = _key_material(root)
    state_key = base64.urlsafe_b64encode(hmac.digest(key, b"cegep-mcp oauth storage", "sha256"))
    state = root / "oauth"
    state.mkdir(exist_ok=True, mode=0o700)
    return SingleUserGitHubProvider(
        allowed_user=allowed_user,
        client_id=client_id,
        client_secret=client_secret,
        base_url=public_url,
        required_scopes=[],  # The public GitHub login is available without additional scopes.
        client_storage=FernetEncryptionWrapper(
            FileTreeStore(data_directory=state),
            fernet=Fernet(state_key),
            raise_on_decryption_error=False,
        ),
        jwt_signing_key=hmac.digest(key, b"cegep-mcp oauth signing", "sha256"),
    )
