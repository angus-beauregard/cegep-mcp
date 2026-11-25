import json

import pyotp
import pytest
from typer.testing import CliRunner

from cegep_mcp import secrets
from cegep_mcp.cli import app

VALUES = {
    "username": "0000000",
    "password": "not-a-real-password",  # pragma: allowlist secret
    "totp_secret": pyotp.random_base32(),  # pragma: allowlist secret
}


@pytest.fixture(autouse=True)
def file_backend(tmp_path, monkeypatch):
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path))
    monkeypatch.setenv("CEGEP_MCP_SECRET_BACKEND", "file")
    monkeypatch.delenv("CEGEP_MCP_SECRET_KEY_FILE", raising=False)


def test_round_trip_is_encrypted_and_private(tmp_path):
    secrets.store_credentials(VALUES)
    assert secrets.credentials() == VALUES
    blob = (tmp_path / "secrets/credentials.enc").read_bytes()
    assert b"not-a-real-password" not in blob and VALUES["totp_secret"].encode() not in blob
    for name in ("credentials.enc", "key"):
        assert oct((tmp_path / "secrets" / name).stat().st_mode & 0o777) == "0o600"
    assert oct((tmp_path / "secrets").stat().st_mode & 0o777) == "0o700"


def test_key_can_live_in_a_separate_mounted_file(tmp_path, monkeypatch):
    mounted = tmp_path / "elsewhere" / "key"
    monkeypatch.setenv("CEGEP_MCP_SECRET_KEY_FILE", str(mounted))
    secrets.store_credentials(VALUES)
    assert mounted.exists() and not (tmp_path / "secrets/key").exists()
    assert secrets.credentials() == VALUES


def test_wrong_key_and_missing_credentials_fail_safely(tmp_path):
    with pytest.raises(RuntimeError):
        secrets.credentials()
    secrets.store_credentials(VALUES)
    (tmp_path / "secrets/key").write_bytes(b"A" * 43 + b"=")
    with pytest.raises(RuntimeError):
        secrets.credentials()
    with pytest.raises(ValueError):
        secrets.store_credentials({"username": "x", "password": "", "totp_secret": "y"})


def test_export_refuses_a_terminal_and_import_round_trips(tmp_path):
    secrets.store_credentials(VALUES)
    out = CliRunner().invoke(app, ["credentials-export"])
    assert out.exit_code == 0 and json.loads(out.output) == VALUES  # piped output, not a tty
    secrets.FileStore().delete_all()
    result = CliRunner().invoke(app, ["credentials-import"], input=out.output)
    assert result.exit_code == 0, result.output
    assert secrets.credentials() == VALUES
    assert "not-a-real-password" not in result.output


def test_purge_removes_the_encrypted_file_and_key(tmp_path):
    secrets.store_credentials(VALUES)
    result = CliRunner().invoke(app, ["purge"])
    assert result.exit_code == 0
    assert not tmp_path.exists()


def test_authenticator_keys_are_normalised_and_bad_ones_get_a_helpful_message():
    seed = pyotp.random_base32()
    spaced = " ".join(seed[i : i + 4] for i in range(0, len(seed), 4)).lower()
    assert secrets.normalize_seed(spaced) == seed
    assert secrets.normalize_seed(f"otpauth://totp/x?secret={seed}&issuer=y") == seed
    for bad in ("", "short", "not base32 !!!", "otpauth://totp/x?issuer=y"):
        with pytest.raises(ValueError, match="authenticator key"):
            secrets.normalize_seed(bad)


def test_cli_shows_a_friendly_error_not_a_traceback_for_a_bad_key():
    result = CliRunner().invoke(
        app, ["credentials-import"], input='{"username":"1","password":"2","totp_secret":"nope"}'
    )
    assert result.exit_code != 0 and "Traceback" not in result.output
    assert "authenticator key" in result.output


@pytest.mark.asyncio
async def test_scheduler_waits_quietly_until_setup_is_finished(tmp_path, monkeypatch):
    from cegep_mcp.config import Config
    from cegep_mcp.jobs import scheduler

    calls = []

    async def spy(config, scope):
        calls.append(scope)

    monkeypatch.setattr(scheduler, "run_scrape", spy)
    monkeypatch.setattr(
        scheduler,
        "datetime",
        type(
            "D",
            (),
            {"now": staticmethod(lambda tz: __import__("datetime").datetime(2026, 1, 1, 12, 0))},
        ),
    )
    config = Config(root=tmp_path)
    await scheduler.scheduled_scrape(config)
    assert calls == []  # no login stored yet, no session
    secrets.store_credentials(VALUES)
    await scheduler.scheduled_scrape(config)
    assert calls == ["all"]


def test_a_stored_login_is_never_silently_replaced():
    secrets.store_credentials(VALUES)
    other = json.dumps(VALUES | {"username": "9999999"})
    refused = CliRunner().invoke(app, ["credentials-import"], input=other)
    assert refused.exit_code != 0 and "already stored" in refused.output
    assert secrets.credentials()["username"] == VALUES["username"]  # untouched
    replaced = CliRunner().invoke(app, ["credentials-import", "--replace"], input=other)
    assert replaced.exit_code == 0 and secrets.credentials()["username"] == "9999999"
    declined = CliRunner().invoke(app, ["credentials-set"], input="n\n")
    assert declined.exit_code != 0 and secrets.credentials()["username"] == "9999999"
