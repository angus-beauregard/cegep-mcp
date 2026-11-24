from cegep_mcp.adapters.local.storage import LocalBlobs
from cegep_mcp.documents import rtf_text
from cegep_mcp.library import place, retire, safe, stamp


def test_titles_cannot_escape_the_library(tmp_path):
    blobs = LocalBlobs(tmp_path)
    assert "/" not in safe("../../etc/passwd") and ".." not in safe("../x")
    record = {
        "course_id": "c1",
        "course_code": "101-ABC-05",
        "title": "../../escape",
        "category": "..",
        "kind": "link",
        "external_url": "https://example.org/<a>&b",
        "posted_at": "Sep 1, 2026",
    }
    place(blobs, record)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and all(p.resolve().is_relative_to(tmp_path.resolve()) for p in files)
    assert "&amp;" in next(p for p in files if p.suffix == ".webloc").read_text()
    retire(blobs, record)
    assert all("_removed" in str(p) for p in tmp_path.rglob("*") if p.is_file())


def test_dates_and_rtf():
    assert stamp("Aug\xa023, 2026") == "2026-08-23" and stamp("nonsense") == "undated"
    text = rtf_text(r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 Caf\'e9 notes\par second line}")
    assert "Café notes" in text and "second line" in text
