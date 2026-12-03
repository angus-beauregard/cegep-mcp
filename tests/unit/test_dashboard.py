import yaml
from starlette.testclient import TestClient

from cegep_mcp import settings
from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.config import Config
from cegep_mcp.dashboard import create_dashboard, token_for

BASE = "http://127.0.0.1:8766"


def client(tmp_path):
    config = Config(root=tmp_path)
    SQLiteIndex(tmp_path / "index.sqlite3").upsert(
        "status",
        "reconciliation",
        {"verified": True, "complete": False, "problems": [], "unverifiable": [], "checked": 3},
    )
    return TestClient(create_dashboard(config), base_url=BASE), token_for(tmp_path)


def signed_in(tmp_path):
    http, token = client(tmp_path)
    assert http.get(f"/?token={token}", follow_redirects=False).status_code == 303
    return http


def test_requires_the_private_token_and_a_local_host(tmp_path):
    http, token = client(tmp_path)
    assert http.get("/").status_code == 401
    assert http.get("/api/status").status_code == 401
    assert http.get("/?token=wrong", follow_redirects=False).status_code == 401
    assert http.get("/", params={"token": "é"}, follow_redirects=False).status_code == 401
    rebinding = TestClient(create_dashboard(Config(root=tmp_path)), base_url="http://evil.test")
    assert rebinding.get(f"/?token={token}").status_code == 401
    assert signed_in(tmp_path).get("/").status_code == 200


def test_status_has_no_private_data(tmp_path):
    http = signed_in(tmp_path)
    response = http.get("/api/status")
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["reconciliation"]["verified"] is True
    assert {"checklist", "storage", "counts", "settings"} <= set(body)
    assert "password" not in http.get("/api/status").text.lower().replace("credentials", "")


def test_settings_are_validated_and_private(tmp_path):
    http = signed_in(tmp_path)
    headers = {"Origin": BASE}
    assert http.post("/api/settings", json={"search_depth": "fast"}).status_code == 403
    assert (
        http.post(
            "/api/settings", json={"search_depth": "fast"}, headers={"Origin": "http://evil.test"}
        )
    ).status_code == 403
    assert (
        http.post("/api/settings", json={"search_depth": "wild"}, headers=headers).status_code
        == 400
    )
    assert (
        http.post("/api/settings", json={"base_url": "https://evil"}, headers=headers).status_code
        == 400
    )
    assert (
        http.post("/api/settings", json={"interval_hours": 99}, headers=headers).status_code == 400
    )
    ok = http.post(
        "/api/settings",
        json={
            "search_depth": "fast",
            "interval_hours": 6,
            "mio_body_days": None,
            "mark_as_read": "avoid",
        },
        headers=headers,
    )
    assert ok.status_code == 200
    path = tmp_path / "config.yaml"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    saved = yaml.safe_load(path.read_text())
    assert saved["search_depth"] == "fast" and saved["mark_as_read"] == "avoid"
    assert Config(root=tmp_path, **saved).interval_hours == 6


def test_validate_rejects_bad_types():
    for bad in ({"interval_hours": True}, {"interval_hours": "3"}, {"events_months_back": -1}):
        try:
            settings.validate(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_extra_hosts_are_allowed_only_when_configured(tmp_path):
    from cegep_mcp.dashboard import create_dashboard, token_for

    config = Config(root=tmp_path)
    token = token_for(tmp_path)
    lan = TestClient(
        create_dashboard(config, 8766, ["192.168.18.61"]), base_url="http://192.168.18.61:8766"
    )
    assert lan.get(f"/?token={token}", follow_redirects=False).status_code == 303
    default = TestClient(create_dashboard(config, 8766), base_url="http://192.168.18.61:8766")
    assert default.get(f"/?token={token}", follow_redirects=False).status_code == 401


def test_serving_beyond_localhost_requires_a_bearer_token(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from cegep_mcp.cli import app

    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("CEGEP_MCP_BEARER_TOKEN", raising=False)
    result = CliRunner().invoke(app, ["serve", "--http", "--host", "0.0.0.0"])
    assert result.exit_code != 0 and "BEARER" in result.output.upper()


def test_setup_adds_claude_desktop_without_touching_other_servers(tmp_path, monkeypatch):
    import sys

    from typer.testing import CliRunner

    from cegep_mcp.cli import app

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path / "data"))
    claude = tmp_path / "Library/Application Support/Claude/claude_desktop_config.json"
    claude.parent.mkdir(parents=True)
    claude.write_text('{"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}')
    result = CliRunner().invoke(app, ["setup"])
    assert result.exit_code == 0, result.output
    saved = __import__("json").loads(claude.read_text())
    assert saved["theme"] == "dark" and saved["mcpServers"]["other"] == {"command": "x"}
    entry = saved["mcpServers"]["cegep-mcp"]
    assert entry["args"] == ["serve"] and entry["command"].endswith("cegep-mcp")
    assert oct(claude.stat().st_mode & 0o777) == "0o600"


def test_setup_refuses_politely_off_macos(monkeypatch, tmp_path):
    import sys

    from typer.testing import CliRunner

    from cegep_mcp.cli import app

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("CEGEP_MCP_HOME", str(tmp_path))
    result = CliRunner().invoke(app, ["setup"])
    assert result.exit_code != 0 and "macOS-only" in result.output


def test_dashboard_study_metadata_only(tmp_path):
    from cegep_mcp import study

    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert("courses", "calc-course-id", {"code": "MATH-101"})
    base = {
        "course": "calc-course-id",
        "title": "<script>Saved title</script>",
        "item_type": "notes",
        "content_text": "Private study body",
        "provenance": "teacher_provided",
        "confidence": "high",
        "source": "chat",
    }
    study.save(index, [base, base | {"confidence": "low"}])
    removed = study.save(index, [base | {"title": "Removed title"}])[0]
    study.remove(index, removed["id"])
    http = signed_in(tmp_path)
    body = http.get("/api/status")
    records = body.json()["study"]
    assert records["counts"] == [
        {"course": "MATH-101", "lane": "context", "count": 1},
        {"course": "MATH-101", "lane": "fact", "count": 1},
    ]
    assert {row["title"] for row in records["newest"]} == {base["title"]}
    assert base["content_text"] not in body.text
    assert "Removed title" not in body.text
    assert "text(row.title)" in http.get("/").text
