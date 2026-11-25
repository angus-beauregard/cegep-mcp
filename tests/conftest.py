"""Safety net: tests never touch the developer's real Keychain, credentials or data folder."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_secrets_and_home(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setenv("CEGEP_MCP_SECRET_BACKEND", "file")  # pragma: allowlist secret
    monkeypatch.delenv("CEGEP_MCP_SECRET_KEY_FILE", raising=False)
    monkeypatch.delenv("CEGEP_MCP_SELECTORS", raising=False)
