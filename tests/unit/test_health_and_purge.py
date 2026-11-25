import json

from typer.testing import CliRunner

from cegep_mcp import health
from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.cli import app
from cegep_mcp.config import Config


def test_doctor_names_the_failing_page_and_field_without_private_data(tmp_path):
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert(
        "status", "scrape", {"state": "failed", "error": "courses: title or description missing"}
    )
    index.upsert(
        "messages", "m", {"subject": "SECRET SUBJECT", "body": "SECRET BODY", "sender": "SECRET"}
    )
    index.upsert("grades", "g", {"score": 97.123, "title": "SECRET GRADE"})
    report = health.report(Config(root=tmp_path))
    text = "\n".join(report["lines"])
    assert "courses: title or description missing" in text
    assert report["ok"] is False
    assert "SECRET" not in text and "97.123" not in text
    assert "1 messages" in text and "1 grades" in text


def test_doctor_reports_broken_scraper_and_unknown_types(tmp_path):
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert("status", "health", {"consecutive_failures": 3, "scraper_broken": True})
    index.upsert("documents", "d", {"kind": "unknown", "title": "x"})
    report = health.report(Config(root=tmp_path))
    assert report["scraper_broken"] is True and report["unknown_item_types"] == 1
    assert any("BROKEN" in line for line in report["lines"])


def test_launchd_job_runs_the_scheduled_command():
    plist = health.launchd_plist("/usr/local/bin/cegep-mcp", 3)
    assert "<string>scheduled-scrape</string>" in plist and "<integer>10800</integer>" in plist


def test_purge_removes_data_and_keychain_entries(tmp_path, monkeypatch):
    import keyring

    home = tmp_path / "home"
    monkeypatch.setenv("CEGEP_MCP_HOME", str(home))
    monkeypatch.setenv("CEGEP_MCP_SECRET_BACKEND", "keychain")
    config = Config.load()
    (config.root / "data" / "x.txt").write_text("private")
    SQLiteIndex(config.root / "index.sqlite3").upsert("grades", "g", {"score": 1})
    deleted = []
    monkeypatch.setattr(keyring, "delete_password", lambda service, name: deleted.append(name))
    result = CliRunner().invoke(app, ["purge"])
    assert result.exit_code == 0, result.output
    assert not home.exists()
    assert sorted(deleted) == ["password", "totp_secret", "username"]


def test_doctor_command_exit_code_and_json(tmp_path, monkeypatch):
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path / "h"))
    result = CliRunner().invoke(app, ["doctor", "--as-json"])
    assert result.exit_code == 1  # nothing scraped yet is not healthy
    assert json.loads(result.output)["ok"] is False


def test_trial_statistics_from_the_run_log(tmp_path):
    from datetime import UTC, datetime, timedelta

    config = Config(root=tmp_path)
    assert health.trial(config) == {"runs": 0}
    logs = tmp_path / "logs"
    logs.mkdir()
    start = datetime.now(UTC) - timedelta(days=15)
    rows = [
        {"at": (start + timedelta(hours=3 * n)).isoformat(), "scope": "all", "outcome": "ok"}
        for n in range(100)
    ]
    rows[5]["outcome"] = "failed"
    rows.append({"at": start.isoformat(), "scope": "mio", "outcome": "failed"})  # not a full run
    (logs / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    trial = health.trial(config)
    assert (trial["runs"], trial["ok_runs"]) == (100, 99) and trial["passed"] is True
    rows[10]["outcome"] = rows[11]["outcome"] = rows[12]["outcome"] = rows[13]["outcome"] = "failed"
    rows[14]["outcome"] = "failed"
    (logs / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    assert health.trial(config)["passed"] is False  # 94% is below the bar
