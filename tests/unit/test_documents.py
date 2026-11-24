import io

from icalendar import Calendar
from pypdf import PdfWriter

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
from cegep_mcp.calendar.feed import build_calendar
from cegep_mcp.documents import Documents


def test_hundred_page_pdf_and_page_render(tmp_path):
    writer = PdfWriter()
    for _ in range(100):
        writer.add_blank_page(width=100, height=100)
    stream = io.BytesIO()
    writer.write(stream)
    index = SQLiteIndex(tmp_path / "i.db")
    documents = Documents(LocalBlobs(tmp_path / "blobs"), index)
    doc = documents.ingest(
        "synthetic", "synthetic.pdf", stream.getvalue(), {"course_id": "c", "title": "Synthetic"}
    )
    assert doc["pages"] == 100
    assert doc["visual_pages"] == list(range(1, 101))
    assert documents.page_image("synthetic", 7).read_bytes().startswith(b"\x89PNG")
    assert all(row["page"] == 7 for row in documents.read("synthetic", "7"))
    assert "image-heavy" in documents.read("synthetic", "7")[0]["text"]


def test_calendar_escaping_and_stable_ids(tmp_path):
    index = SQLiteIndex(tmp_path / "i.db")
    index.upsert(
        "evaluations",
        "one",
        {"title": "Test, quiz; newline\nnext", "due_date": "2026-11-25T12:00:00-05:00"},
    )
    first = Calendar.from_ical(build_calendar(index))
    second = Calendar.from_ical(build_calendar(index))
    assert len(first.walk("VEVENT")) == 1
    assert first.walk("VEVENT")[0]["UID"] == second.walk("VEVENT")[0]["UID"]
    assert str(first.walk("VEVENT")[0]["SUMMARY"]) == "Test, quiz; newline\nnext"
