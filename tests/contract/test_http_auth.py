"""Exercise HTTP authentication without contacting GitHub or Omnivox."""

import base64
import hashlib
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from bs4 import BeautifulSoup
from cryptography.fernet import Fernet
from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken
from fastmcp.server.auth.providers.github import GitHubTokenVerifier
from typer.testing import CliRunner

from cegep_mcp.cli import app
from cegep_mcp.config import Config
from cegep_mcp.mcp.auth import GITHUB_ENV, AuthConfigError
from cegep_mcp.mcp.server import create_server

PUBLIC_URL = "https://mcp.example.com"
OAUTH_ENV = dict(zip(GITHUB_ENV, ("test-app", "test-value", PUBLIC_URL, "local-student")))
BEARER_ENV = "CEGEP_MCP_BEARER_TOKEN"


@pytest.fixture(autouse=True)
def auth_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path))
    for name in (*GITHUB_ENV, BEARER_ENV):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def github_env(monkeypatch):
    for name, value in OAUTH_ENV.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize("missing", GITHUB_ENV)
def test_incomplete_oauth_fails_even_with_bearer(github_env, monkeypatch, missing):
    monkeypatch.delenv(missing)
    monkeypatch.setenv(BEARER_ENV, "test-bearer")
    with pytest.raises(AuthConfigError, match=missing):
        create_server(Config.load())


def test_invalid_public_url(github_env, monkeypatch):
    monkeypatch.setenv("CEGEP_MCP_PUBLIC_URL", "https://mcp.example.com/mcp")
    with pytest.raises(AuthConfigError, match="must be an HTTPS origin"):
        create_server(Config.load())


@pytest.mark.parametrize(
    ("host", "method", "exit_code"),
    [
        ("127.0.0.1", None, 0),
        ("0.0.0.0", None, 2),
        ("0.0.0.0", "bearer", 0),
        ("0.0.0.0", "github", 0),
        ("127.0.0.1", "github", 0),
        ("0.0.0.0", "incomplete", 2),
    ],
)
def test_serve_bind_rule(monkeypatch, host, method, exit_code):
    calls = []
    monkeypatch.setattr(FastMCP, "run", lambda self, **kwargs: calls.append(kwargs))
    if method == "bearer":
        monkeypatch.setenv(BEARER_ENV, "test-bearer")
    if method == "github":
        for name, value in OAUTH_ENV.items():
            monkeypatch.setenv(name, value)
    if method == "incomplete":
        monkeypatch.setenv(GITHUB_ENV[0], "test-app")

    result = CliRunner().invoke(app, ["serve", "--http", "--host", host])
    assert result.exit_code == exit_code, result.output
    if exit_code:
        assert not calls
        assert ("GitHub OAuth requires" if method else "Binding beyond localhost") in result.output
    else:
        expected = {"transport": "http", "host": host, "port": 8765}
        if method == "github":
            expected.update(
                allowed_hosts=["mcp.example.com"],
                allowed_origins=[f"{PUBLIC_URL}/"],
                uvicorn_config={"access_log": False},
            )
        assert calls == [expected]


@asynccontextmanager
async def http_client():
    server = create_server(Config.load())
    app = server.http_app(
        stateless_http=True,
        json_response=True,
        host_origin_protection="auto",
        allowed_hosts=["mcp.example.com"],
        allowed_origins=[PUBLIC_URL],
    )

    async def tls_proxy_backend(scope, receive, send):
        await app({**scope, "scheme": "http"}, receive, send)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(tls_proxy_backend), base_url=PUBLIC_URL
        ) as client,
    ):
        yield server, client


async def initialize(client, token):
    return await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
    )


async def test_static_bearer(monkeypatch):
    monkeypatch.setenv(BEARER_ENV, "test-bearer")
    async with http_client() as (_, client):
        assert (await initialize(client, "test-bearer")).status_code == 200
        assert (await initialize(client, "wrong-bearer")).status_code == 401
        assert (await client.get("/.well-known/oauth-authorization-server")).status_code == 404


@pytest.mark.parametrize("mounted_key", [False, True])
async def test_oauth_registration_pkce_and_login_after_restart(
    github_env, monkeypatch, tmp_path, mounted_key
):
    monkeypatch.setenv(BEARER_ENV, "test-bearer")
    if mounted_key:
        key_path = tmp_path / "docker-secret"
        key_path.write_bytes(Fernet.generate_key())
        monkeypatch.setenv("CEGEP_MCP_SECRET_KEY_FILE", str(key_path))

    upstream_token = "fake-upstream-token"
    fetch_token = AsyncMock(return_value={"access_token": upstream_token, "token_type": "bearer"})

    @asynccontextmanager
    async def upstream_client(self):
        yield SimpleNamespace(fetch_token=fetch_token)

    login = "Local-Student"

    async def verify_upstream(self, token):
        assert token == upstream_token
        claims = {} if login is None else {"login": login}
        return AccessToken(token=token, client_id="1", scopes=[], claims=claims)

    monkeypatch.setattr(GitHubTokenVerifier, "verify_token", verify_upstream)

    redirect_uri = "https://claude.ai/api/mcp/auth_callback"
    verifier = "v" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode()
    async with http_client() as (server, client):
        monkeypatch.setattr(type(server.auth), "_upstream_oauth_client", upstream_client)
        metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
        assert "S256" in metadata["code_challenge_methods_supported"]
        assert (await client.get("/.well-known/oauth-protected-resource/mcp")).json()[
            "resource"
        ] == f"{PUBLIC_URL}/mcp"
        registration = await client.post(
            metadata["registration_endpoint"],
            json={"redirect_uris": [redirect_uri], "token_endpoint_auth_method": "none"},
        )
        assert registration.status_code == 201
        client_id = registration.json()["client_id"]
        authorize = await client.get(
            metadata["authorization_endpoint"],
            params={
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "state": "client-state",
                "code_challenge": challenge.rstrip("="),
                "code_challenge_method": "S256",
            },
            follow_redirects=True,
        )
        form = BeautifulSoup(authorize.text, "html.parser").select_one("form")
        assert form is not None
        approval = await client.post(
            authorize.url.join(form["action"]),
            headers={"Origin": PUBLIC_URL},
            data={
                "txn_id": form.select_one('[name="txn_id"]')["value"],
                "csrf_token": form.select_one('[name="csrf_token"]')["value"],
                "action": "approve",
            },
        )
        assert approval.status_code == 302, BeautifulSoup(approval.text, "html.parser").get_text()
        upstream = parse_qs(urlsplit(approval.headers["location"]).query)
        assert upstream["redirect_uri"] == [f"{PUBLIC_URL}/auth/callback"]
        callback = await client.get(
            "/auth/callback", params={"state": upstream["state"][0], "code": "upstream-code"}
        )
        assert callback.status_code == 302
        code = parse_qs(urlsplit(callback.headers["location"]).query)["code"][0]
        exchange = {
            "client_id": client_id,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
        invalid = await client.post("/token", data={**exchange, "code_verifier": "w" * 43})
        assert invalid.status_code == 401
        assert invalid.json()["error"] == "invalid_grant"
        token = await client.post("/token", data={**exchange, "code_verifier": verifier})
        assert token.status_code == 200
        access_token = token.json()["access_token"]

    async with http_client() as (restarted, client):
        assert await restarted.auth.get_client(client_id) is not None
        assert (await initialize(client, "test-bearer")).status_code == 401
        assert (await initialize(client, access_token)).status_code == 200
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        }
        listed = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
        assert listed.status_code == 200
        assert "status" in {tool["name"] for tool in listed.json()["result"]["tools"]}
        called = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "status", "arguments": {}},
            },
            headers=headers,
        )
        assert called.status_code == 200
        assert called.json()["result"].get("isError", False) is False
        for login in ("different-user", None, 42):
            assert (await initialize(client, access_token)).status_code == 401

    state_files = [path for path in (tmp_path / "oauth").rglob("*") if path.is_file()]
    assert state_files
    assert all(upstream_token.encode() not in path.read_bytes() for path in state_files)
