from pathlib import Path

import pytest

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


def test_schedule_from_card_description():
    items = parsers.schedule_from("Lect. 00018 - Mon 9:05, Wed 13:30, Ada Lovelace", "c", "Biology")
    assert [(i["weekday"], i["start_time"]) for i in items] == [(0, "09:05"), (2, "13:30")]
    assert parsers.schedule_from("Group 00001 — Example Teacher", "c", "x") == []
    assert parsers.teacher_from("Lect. 00018 - Mon 13:30, Ada Lovelace") == "Ada Lovelace"
    assert parsers.schedule_from("Lun 8:00, mar 10:30", "c", "x")[1]["weekday"] == 1


@pytest.mark.asyncio
async def test_a_half_rendered_message_list_is_waited_out_not_misread(tmp_path, monkeypatch):
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.engine import Scraper

    row = '<tr class="norm" id="tr{n}"><td><div data-message="m{n}"></div></td><td class="lsTdTitle"><em>S</em></td></tr>'
    full = '<table id="lstMIO">' + "".join(row.format(n=n) for n in (1, 2)) + "</table>"
    half = '<table id="lstMIO">' + row.format(n=1) + '<tr class="norm" id="tr2"><td>still loading'
    reads = iter([half, half, full, full, full])

    class Frame:
        async def content(self):
            return next(reads)

    async def no_sleep(_):
        return None

    monkeypatch.setattr("cegep_mcp.scraper.engine.asyncio.sleep", no_sleep)
    rows = await Scraper(Config(root=tmp_path)).settled_rows(Frame())
    assert [r["id"] for r in rows] == ["m1", "m2"]
