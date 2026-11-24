from pathlib import Path

from cegep_mcp.scraper import parsers
from cegep_mcp.scraper.login import SELECTORS
from cegep_mcp.scraper.parsers import portal_counts

FIXTURES = Path(__file__).parents[2] / "fixtures"
BASE = "https://college-lea.omnivox.ca/cvir/ddle/ListeDocuments.aspx"


def test_every_listed_item_is_kept_across_row_classes_and_kinds():
    items, downloads = parsers.documents(
        (FIXTURES / "documents_rich.html").read_text(), SELECTORS["lea"], "c", BASE
    )
    by_id = {item["id"]: item for item in items}
    assert {i: item["kind"] for i, item in by_id.items()} == {
        "plan": "file",
        "a": "file",
        "b": "file",
        "c": "link",
        "d": "video",
        "doce": "unknown",  # no document id in the link: row id is used, item still stored
    }
    assert set(downloads) == {"plan", "a", "b", "d"}  # files, plus the video page to resolve
    assert by_id["plan"]["course_plan"] is True and by_id["plan"]["category"] == "[PLAN_COURS]"
    assert by_id["a"]["category"] == "Week notes" and by_id["a"]["unseen"] is True
    assert by_id["a"]["posted_at"] == "Sep 1, 2026"
    assert (by_id["a"]["listed_file"], by_id["a"]["listed_size"]) == ("one.pptx", "3 MB")
    assert by_id["plan"]["description"] == "Read first"
    assert by_id["c"]["external_url"] == "https://example.org/watch?v=abc"
    assert by_id["d"]["portal_path"].lower().endswith("visualisevideo.aspx")


def test_portal_counts_read_the_landing_checksums():
    html = (FIXTURES / "courses.html").read_text()
    counts = portal_counts(html, SELECTORS["courses"], SELECTORS["counts"])
    only = next(iter(counts.values()))
    assert only["documents"] == 1 and only["assignments"] == 1
    assert only["new_documents"] is None  # absent text is unverifiable, never zero
