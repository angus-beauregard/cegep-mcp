"""Sending an approved draft through the fake portal's compose page."""

import json

import pytest

from cegep_mcp import drafts, sending
from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.config import Config
from cegep_mcp.scraper.login import authenticate
from tests.e2e.test_fake_portal import _login_stub, portal  # noqa: F401


@pytest.fixture
async def world(portal, tmp_path, monkeypatch):  # noqa: F811
    from fake_omnivox import app as fake

    url, scenario = portal
    fake.SENT_MESSAGES.clear()
    (tmp_path / "session").mkdir()
    config = Config(root=tmp_path, base_url=url, send_min_gap_seconds=0)
    _login_stub(monkeypatch)
    await authenticate(config)
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert("courses", "c", {"name": "BIOLOGY", "code": "101", "teacher": "Example Teacher"})
    return config, index, fake


def make_draft(
    index, to="Example Teacher", subject="Missing class", body="Hello,\nI will be absent."
):
    drafts.new_draft(
        index, "d1", {"type": "new", "to": to, "subject": subject, "body": body, "id": "d1"}
    )
    return index.get("drafts", "d1")


def approve(index, draft_id="d1"):
    record = sending.request_approval(index, draft_id, index.get("drafts", draft_id))
    sending.decide(index, draft_id, record["fingerprint"], True, "test")


@pytest.mark.asyncio
async def test_unapproved_and_edited_drafts_cannot_be_sent(world):
    config, index, fake = world
    make_draft(index)
    with pytest.raises(sending.SendRefused, match="not been approved"):
        await sending.deliver(config, index, "d1")
    approve(index)
    index.upsert("drafts", "d1", index.get("drafts", "d1") | {"body": "A different text"})
    with pytest.raises(sending.SendRefused, match="not been approved"):
        await sending.deliver(config, index, "d1")
    assert fake.SENT_MESSAGES == []


@pytest.mark.asyncio
async def test_prepare_only_fills_the_form_and_sends_nothing(world):
    config, index, fake = world
    make_draft(index)
    approve(index)
    result = await sending.deliver(config, index, "d1", final=False)
    assert result["state"] == "prepared_not_sent" and result["recipient_confirmed"] is True
    assert fake.SENT_MESSAGES == []
    assert sending.is_approved(index, "d1", index.get("drafts", "d1"))  # approval not spent


@pytest.mark.asyncio
async def test_an_approved_draft_is_sent_exactly_once_and_confirmed(world):
    config, index, fake = world
    make_draft(index)
    approve(index)
    result = await sending.deliver(config, index, "d1")
    assert result["state"] == "sent" and result["confirmed_in_sent_folder"] is True
    [message] = fake.SENT_MESSAGES
    assert message["subject"] == "Missing class" and "Teacher, Example" in message["to"]
    assert message["body"].strip().splitlines() == ["Hello,", "I will be absent."]
    assert index.get("drafts", "d1")["status"] == "sent"
    for _ in range(2):  # neither a second call nor a fresh approval request can resend it
        with pytest.raises(sending.SendRefused):
            await sending.deliver(config, index, "d1")
    assert len(fake.SENT_MESSAGES) == 1
    log = (config.root / "logs/sends.jsonl").read_text()
    assert json.loads(log.splitlines()[0])["outcome"] == "sent" and "Missing class" not in log


@pytest.mark.asyncio
async def test_recipients_are_restricted_and_limits_apply(world):
    config, index, fake = world
    make_draft(index, to="Random Stranger")
    approve(index)
    with pytest.raises(sending.SendRefused, match="teachers"):
        await sending.deliver(config, index, "d1")
    make_draft(index, to="Teacher")  # one word could match too much
    with pytest.raises(sending.SendRefused):
        await sending.deliver(config, index, "d1")
    capped = Config(
        root=config.root, base_url=config.base_url, max_sends_per_day=1, send_min_gap_seconds=0
    )
    make_draft(index)
    approve(index)
    await sending.deliver(capped, index, "d1")
    drafts.new_draft(
        index,
        "d2",
        {"type": "new", "to": "Example Teacher", "subject": "Again", "body": "x", "id": "d2"},
    )
    approve(index, "d2")
    with pytest.raises(sending.SendRefused, match="Daily limit"):
        await sending.deliver(capped, index, "d2")
    assert len(fake.SENT_MESSAGES) == 1


@pytest.mark.asyncio
async def test_an_ambiguous_recipient_search_aborts_before_sending(world):
    config, index, fake = world
    fake.PEOPLE.append("Teacher, Example")  # two identical search results
    try:
        make_draft(index)
        approve(index)
        with pytest.raises(sending.SendRefused, match="exact matches"):
            await sending.deliver(config, index, "d1")
        assert fake.SENT_MESSAGES == []
        assert sending.is_approved(index, "d1", index.get("drafts", "d1"))  # nothing was sent
    finally:
        fake.PEOPLE.pop()
