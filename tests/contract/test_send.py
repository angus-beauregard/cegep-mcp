"""The approval gate on send_draft: the human decides, never the model."""

import pytest
from fastmcp import Client

from cegep_mcp import drafts, sending
from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.config import Config
from cegep_mcp.dashboard import pending_sends
from cegep_mcp.mcp.server import create_server


@pytest.fixture
def setup(tmp_path, monkeypatch):
    index = SQLiteIndex(tmp_path / "index.sqlite3")
    index.upsert("courses", "c", {"name": "BIOLOGY", "teacher": "Example Teacher"})
    drafts.new_draft(
        index,
        "d1",
        {
            "id": "d1",
            "type": "new",
            "to": "Example Teacher",
            "subject": "Absence",
            "body": "I will miss class.",
        },
    )
    calls = []

    async def fake_deliver(config, idx, draft_id, final=True):
        calls.append(draft_id)
        return {"state": "sent", "confirmed_in_sent_folder": True}

    monkeypatch.setattr(sending, "deliver", fake_deliver)
    return index, Config(root=tmp_path), calls


@pytest.mark.asyncio
async def test_the_clients_confirmation_prompt_decides(setup):
    index, config, calls = setup
    seen = []

    async def human_says_yes(message, response_type, params, context):
        seen.append(message)
        return "Send this message"

    async with Client(create_server(config), elicitation_handler=human_says_yes) as client:
        result = await client.call_tool("send_draft", {"draft_id": "d1"})
    assert result.data["items"][0]["state"] == "sent" and calls == ["d1"]
    assert (
        "I will miss class." in seen[0] and "Example Teacher" in seen[0]
    )  # the human saw the text


@pytest.mark.asyncio
async def test_declining_sends_nothing(setup):
    index, config, calls = setup

    async def human_says_no(message, response_type, params, context):
        return "Do not send"

    async with Client(create_server(config), elicitation_handler=human_says_no) as client:
        result = await client.call_tool("send_draft", {"draft_id": "d1"})
    assert result.data["items"][0]["state"] == "declined" and calls == []
    assert index.get("send_approvals", "d1")["state"] == "denied"


@pytest.mark.asyncio
async def test_without_a_prompt_the_dashboard_is_the_only_way_to_approve(setup):
    index, config, calls = setup
    body = "I will miss class. " + "A" * 5100 + " Final sentence."
    async with Client(create_server(config)) as client:  # this client cannot show a prompt
        await client.call_tool("update_draft", {"id": "d1", "body": body})
        first = await client.call_tool("send_draft", {"draft_id": "d1"})
        assert first.data["items"][0]["state"] == "approval_required" and calls == []
        waiting = pending_sends(index)
        assert [w["draft_id"] for w in waiting] == ["d1"]
        assert waiting[0]["body"] == body
        again = await client.call_tool(
            "send_draft", {"draft_id": "d1"}
        )  # the model cannot self-approve
        assert again.data["items"][0]["state"] == "approval_required" and calls == []
        sending.decide(index, "d1", waiting[0]["fingerprint"], True, "dashboard")
        done = await client.call_tool("send_draft", {"draft_id": "d1"})
        assert done.data["items"][0]["state"] == "sent" and calls == ["d1"]


@pytest.mark.asyncio
async def test_editing_after_the_human_saw_it_voids_the_request(setup):
    index, config, calls = setup
    async with Client(create_server(config)) as client:
        await client.call_tool("send_draft", {"draft_id": "d1"})
        seen = pending_sends(index)[0]["fingerprint"]
        await client.call_tool("update_draft", {"id": "d1", "body": "Completely different text"})
        assert pending_sends(index) == []
        with pytest.raises(sending.SendRefused):
            sending.decide(index, "d1", seen, True, "dashboard")
        result = await client.call_tool("send_draft", {"draft_id": "d1"})
        assert result.data["items"][0]["state"] == "approval_required" and calls == []


@pytest.mark.asyncio
async def test_refusals_never_reach_the_portal(setup):
    index, config, calls = setup
    drafts.new_draft(
        index,
        "d2",
        {"id": "d2", "type": "new", "to": "Some Stranger", "subject": "Hi", "body": "x"},
    )
    drafts.new_draft(index, "d3", {"id": "d3", "type": "new", "to": "", "subject": "", "body": "x"})
    async with Client(create_server(config)) as client:
        for draft in ("d2", "d3"):
            out = (await client.call_tool("send_draft", {"draft_id": draft})).data["items"][0]
            assert out["state"] == "not_sent" and out["sent"] is False
    assert calls == []
