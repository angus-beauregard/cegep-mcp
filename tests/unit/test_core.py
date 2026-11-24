import base64

import pytest

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
from cegep_mcp.core.budget import envelope, text_chunks, tokens
from cegep_mcp.scraper.guard import ReadOnlyGuard


def test_unicode_pagination_round_trip():
    original = "👩🏽‍🎓 évaluation 中文\n" * 1800
    chunks = text_chunks(original)
    cursor = None
    recovered = []
    while True:
        result = envelope(chunks, cursor)
        assert tokens(result) <= 2000
        assert result["approx_tokens"] <= 6000
        recovered.extend(x["text"] for x in result["items"])
        cursor = result["next_cursor"]
        if cursor is None:
            break
    assert "".join(recovered) == original


@pytest.mark.parametrize("cursor", ["bad", base64.urlsafe_b64encode(b"-1").decode()])
def test_bad_cursor(cursor):
    with pytest.raises(ValueError):
        envelope([], cursor)


def test_incremental_index_and_search(tmp_path):
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    assert index.upsert("grades", "g", {"score": 80})
    assert not index.upsert("grades", "g", {"score": 80})
    assert index.upsert("grades", "g", {"score": 90})
    assert len(index.changes("2000")) == 2
    assert index.list("grades", score=90)[0]["id"] == "g"
    assert index.list("grades", score=80) == []
    index.db.execute(
        "INSERT INTO document_chunks VALUES(?,?,?,?,?,?)",
        ("d", "c", "lecture", 1, "Intro", "photosynthesis energy"),
    )
    assert index.search("photosynthesis")[0]["doc_id"] == "d"
    assert index.search("photosynthesis", course="other") == []
    assert index.search('" OR *') == []


def test_blob_escape_and_symlink(tmp_path):
    blobs = LocalBlobs(tmp_path / "data")
    with pytest.raises(ValueError):
        blobs.put("../escaped", b"no")
    (tmp_path / "data/link").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        blobs.put("link/escaped", b"no")


@pytest.mark.parametrize(
    "url,method,kind",
    [
        ("https://college.omnivox.ca/Commun/Composer/Send.aspx", "POST", "document"),
        ("https://college.omnivox.ca/cvir/Service.aspx?Info=unknown", "GET", "document"),
        (
            "https://college.omnivox.ca/cvir/clre/AjoutModifEvent.aspx?cal=classe&mode=mois",
            "GET",
            "document",
        ),
        ("https://college.omnivox.ca/cvir/clre/default.aspx?mode=mois", "GET", "document"),
        ("https://college.omnivox.ca/intr/webpart.ajax?IdWebPart=other", "GET", "document"),
        (
            "https://college.omnivox.ca/intr/webpart.gestion?IdWebPart=other&mode=one",
            "GET",
            "document",
        ),
        ("https://evil.test/intr/", "GET", "document"),
        (
            "https://college.omnivox.ca/intr/Module/ServicesExterne/Skytech.aspx?IdService=PAY",
            "GET",
            "document",
        ),
        ("https://college.omnivox.ca/cvir/ddle/VisualiseDocument.aspx", "POST", "fetch"),
    ],
)
def test_guard_denies_remote_writes(url, method, kind):
    assert not ReadOnlyGuard({"college.omnivox.ca"}).permits(url, method, kind)


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://c-lea.omnivox.ca/cvir/Service.aspx?SID=x&cxvir=y", True),
        ("https://c-lea.omnivox.ca/cvir/InitialiseLea.ovx?Info=x&ReturnUrl=y", True),
        ("https://c-lea.omnivox.ca/cvir/Service.aspx?Info=anything", False),
        ("https://evil.test/cvir/Service.aspx?SID=x", False),
        ("https://c-lea.omnivox.ca/cvir/dtrv/Supprimer.aspx", False),
    ],
)
def test_bootstrap_hops_are_redirect_only_and_never_carry_actions(url, expected):
    guard = ReadOnlyGuard({"c-lea.omnivox.ca"})
    assert guard.bootstrap_hop(url) is expected
    # Not usable as a direct navigation unless the redirect handler approved it.
    assert not guard.permits(url, "GET", "document")


def test_only_mio_page_changes_may_post():
    guard = ReadOnlyGuard({"c-mio.omnivox.ca"})
    page = "https://c-mio.omnivox.ca/WebApplication/Module.MIOE/Commun/Message/MioListe.aspx?x=1"
    pager = "__EVENTTARGET=ctl00%24cntFormulaire%24btnChangerPage&__EVENTARGUMENT=3"
    assert guard.permits(page, "POST", "document", pager)
    for bad in (
        "__EVENTTARGET=ctl00%24cntFormulaire%24btnTriPostback&__EVENTARGUMENT=1",
        "__EVENTTARGET=ctl00%24cntFormulaire%24confirmDelete%24btnAction&__EVENTARGUMENT=1",
        pager + "&ctl00%24cntFormulaire%24hidIDDeleteID=abc",
        "__EVENTTARGET=ctl00%24cntFormulaire%24btnChangerPage&__EVENTARGUMENT=1;drop",
        "",
    ):
        assert not guard.permits(page, "POST", "document", bad)
    assert not guard.permits(page.replace("MioListe", "MioDetail"), "POST", "document", pager)
    assert not guard.permits("https://evil.test/MioListe.aspx", "POST", "document", pager)


@pytest.mark.asyncio
async def test_scrape_refuses_to_run_on_a_full_disk(tmp_path):
    from cegep_mcp.config import Config
    from cegep_mcp.scraper.runner import run_scrape

    config = Config(root=tmp_path, min_free_bytes=10**15)
    assert (await run_scrape(config))["state"] == "low_disk"
