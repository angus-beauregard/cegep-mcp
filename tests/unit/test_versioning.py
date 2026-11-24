import sqlite3

import pytest

from cegep_mcp.adapters.local.storage import SQLiteIndex


@pytest.fixture
def index(tmp_path):
    return SQLiteIndex(tmp_path / "index.sqlite3")


def test_versions_and_field_diffs(index):
    assert index.upsert("evaluations", "t", {"course_id": "c", "due_date": "2026-12-01"})
    assert not index.upsert("evaluations", "t", {"course_id": "c", "due_date": "2026-12-01"})
    assert index.upsert("evaluations", "t", {"course_id": "c", "due_date": "2026-12-05"})
    history = index.history("evaluations", "t")
    assert [(h["version"], h["tag"]) for h in history] == [(1, "superseded"), (2, "current")]
    assert history[0]["data"]["due_date"] == "2026-12-01"
    events = index.changes_after(0)
    assert [e["type"] for e in events] == ["created", "updated"]
    assert events[1]["changed"] == {"due_date": ["2026-12-01", "2026-12-05"]}
    assert index.changes_after(events[0]["seq"]) == events[1:]


def test_removed_is_kept_tagged_and_restorable(index):
    for name in ("a", "b"):
        index.upsert("documents", name, {"course_id": "c", "title": name})
    index.upsert("documents", "other", {"course_id": "x", "title": "other"})
    assert index.mark_missing("documents", {"a"}, course_id="c") == ["b"]
    assert [d["id"] for d in index.list("documents")] == ["a", "other"]
    everything = {d["id"]: d for d in index.list("documents", include_removed=True)}
    assert everything["b"]["record_state"] == "removed" and everything["b"]["removed_at"]
    assert "record_state" not in everything["a"]
    assert index.get("documents", "b")["record_state"] == "removed"
    assert index.history("documents", "b")[0]["tag"] == "removed"
    # Re-saving an annotated record must not persist the annotation.
    assert index.upsert("documents", "b", index.get("documents", "b"))
    assert "record_state" not in index.get("documents", "b")
    assert [e["type"] for e in index.changes_after(0)][-2:] == ["removed", "restored"]
    assert index.mark_missing("documents", {"a", "b"}, course_id="c") == []


def test_status_is_not_versioned(index):
    index.upsert("status", "scrape", {"state": "ok"})
    index.upsert("status", "scrape", {"state": "failed"})
    assert index.changes_after(0) == []
    assert index.get("status", "scrape")["state"] == "failed"


def test_long_values_are_clipped_in_feed_but_kept_in_history(index):
    index.upsert("evaluations", "t", {"instructions": "x" * 500})
    index.upsert("evaluations", "t", {"instructions": "y" * 500})
    changed = index.changes_after(0)[1]["changed"]["instructions"]
    assert all(len(v) < 200 for v in changed)
    assert index.history("evaluations", "t")[0]["data"]["instructions"] == "x" * 500


def test_deleting_draft_removes_its_history(index):
    index.upsert("drafts", "d", {"body": "secret"})
    index.delete_draft("d")
    with pytest.raises(ValueError):
        index.history("drafts", "d")


def test_migrates_pre_versioning_database(tmp_path):
    path = tmp_path / "index.sqlite3"
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE entities (kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
      sha256 TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(kind,id));
    CREATE TABLE change_events (seq INTEGER PRIMARY KEY, type TEXT, entity TEXT,
      entity_id TEXT, old TEXT, new TEXT, detected_at TEXT);
    INSERT INTO entities VALUES ('grades','g','{"id": "g", "score": 1}','abc','2026-01-01T00:00:00+00:00');
    """)
    db.commit()
    db.close()
    index = SQLiteIndex(path)
    assert index.list("grades")[0]["score"] == 1
    assert index.history("grades", "g")[0]["tag"] == "current"
    assert index.upsert("grades", "g", {"score": 2})
    assert [h["tag"] for h in index.history("grades", "g")] == ["superseded", "current"]
    SQLiteIndex(path)  # reopening is idempotent
