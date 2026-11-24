from datetime import date

import pytest

from cegep_mcp import outline
from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
from cegep_mcp.core.search import related, search
from cegep_mcp.core.tags import derive_tags, query_terms

PLAN = """---
{"course_code": "201-SN3-RE"}
---
## Page 1

Course outline. Evaluation schedule
- Test 1 - October 15, 20%
- Test 2 - November 12, 2026 (25%)
- Quiz on week 7
Office hours are on Mondays.
"""


@pytest.fixture
def world(tmp_path):
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    blobs = LocalBlobs(tmp_path / "data")
    index.upsert("courses", "calc", {"name": "INTEGRAL CALCULUS", "code": "201-SN3-RE"})
    index.upsert("courses", "bio", {"name": "CELLULAR BIOLOGY", "code": "101-SN1-RE"})
    blobs.put("markdown/plan.md", PLAN.encode())
    index.upsert(
        "documents",
        "plan",
        {
            "course_id": "calc",
            "title": "Course outline",
            "category": "[PLAN_COURS]",
            "course_plan": True,
            "kind": "file",
            "md_path": "markdown/plan.md",
        },
    )
    index.upsert(
        "documents",
        "practice",
        {
            "course_id": "calc",
            "title": "Test 2 practice problems",
            "category": "Test 2 material",
            "kind": "file",
        },
    )
    index.upsert("documents", "bio-slides", {"course_id": "bio", "title": "Cell division slides"})
    index.db.execute(
        "INSERT INTO document_chunks VALUES(?,?,?,?,?,?)",
        (
            "practice",
            "calc",
            "Test 2 material",
            3,
            "Page 3",
            "Integration by parts: evaluate the integral",
        ),
    )
    index.upsert(
        "evaluations",
        "ev2",
        {
            "course_id": "calc",
            "title": "Test 2",
            "due_date": "2026-11-12T09:00:00",
            "status": "Upcoming",
        },
    )
    index.upsert(
        "calendar_events",
        "cal2",
        {
            "course_id": "calc",
            "title": "Test 2",
            "type": "Assessment",
            "date": "2026-11-14",
            "start": "2026-11-14",
        },
    )
    index.upsert(
        "messages",
        "m1",
        {
            "folder": "inbox",
            "subject": "Test 2 moved",
            "body": "The second test is now on Nov 14.",
            "sender": "Prof",
        },
    )
    outline.refresh(index, blobs, 2026)
    index.rebuild_derived()
    return index


def test_terms_and_tags():
    assert "test-2" in query_terms("What is on test 2 in calculus?")
    tags = derive_tags(
        "documents", {"course_id": "c", "title": "Test 2 practice", "course_plan": True}
    )
    assert {"t:test", "t:test-2", "t:outline", "course:c", "kind:documents"} <= tags


def test_outline_items_are_extracted_with_sources(world):
    items = {i["label"]: i for i in world.list("outline_items")}
    test2 = next(v for k, v in items.items() if "Test 2" in k)
    assert (test2["date"], test2["weight"], test2["confidence"]) == (
        "2026-11-12",
        25.0,
        "heuristic",
    )
    assert next(v for k, v in items.items() if "Test 1" in k)["date"] == "2026-10-15"
    assert any(i["week"] == 7 for i in items.values())
    assert not any("Office hours" in i["label"] for i in items.values())
    assert date.fromisoformat(test2["start"])


def test_thorough_search_reaches_every_stream_and_shows_disagreement(world):
    results = search(world, "what is on test 2 in calculus", "thorough")
    found = {(r["kind"], r["id"]) for r in results}
    assert {("evaluations", "ev2"), ("calendar_events", "cal2"), ("messages", "m1")} <= found
    assert ("documents", "practice") in found and ("documents", "plan") in found
    assert ("documents", "bio-slides") not in found
    practice = next(r for r in results if r["id"] == "practice")
    assert (
        any(m.startswith("page:") for m in practice["matched_by"])
        or "text" in practice["matched_by"]
    )
    dates = {
        r["kind"]: r["date"] for r in results if r["kind"] in ("evaluations", "calendar_events")
    }
    assert dates["evaluations"] != dates["calendar_events"]  # both data points are served
    assert all("provenance" in r and r["provenance"]["stream"] for r in results)


def test_depth_changes_how_much_is_searched(world):
    fast = search(world, "integration by parts", "fast")
    thorough = search(world, "integration by parts", "thorough")
    assert not any(r["id"] == "practice" for r in fast)  # chunk text only searched when thorough
    assert any(r["id"] == "practice" for r in thorough)
    with pytest.raises(ValueError):
        search(world, "x", "wild")
    assert search(world, "the of and", "thorough") == []


def test_removed_items_stay_searchable_but_flagged(world):
    world.mark_missing("messages", set(), folder="inbox")
    world.rebuild_derived()
    hit = next(r for r in search(world, "test 2 moved", "balanced") if r["id"] == "m1")
    assert hit["record_state"] == "removed"


def test_related_items(world):
    other = {(r["kind"], r["id"]) for r in related(world, "evaluations", "ev2")}
    assert ("calendar_events", "cal2") in other


def test_consumer_cursor_only_moves_forward(world):
    assert world.cursor("hermes") == 0
    assert world.ack("hermes", 5) == 5
    assert world.ack("hermes", 3) == 5
