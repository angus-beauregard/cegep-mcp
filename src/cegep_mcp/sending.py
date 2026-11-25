"""Sending a drafted MIO message, only after the human approves that exact text.

Rules enforced here (the AI cannot change any of them):
- only a saved draft with a recipient, subject and body can be sent;
- the recipient must be a course teacher, someone already corresponded with, or the student;
- an approval is bound to a fingerprint of (recipient, subject, body): editing the draft
  invalidates it; it expires after 15 minutes and works once;
- approval comes from the client's confirmation prompt or the local dashboard, never from a
  tool argument;
- at most a few sends per day and a minimum gap between sends;
- a failed or unconfirmed send is never retried automatically."""

import hashlib
import json
import time
from datetime import UTC, datetime, timedelta

from cegep_mcp.adapters.local.storage import SQLiteIndex, now
from cegep_mcp.config import Config
from cegep_mcp.scraper import sender

TTL = timedelta(minutes=15)


class SendRefused(Exception):
    """The message was not sent, for a reason safe to show the user."""


def fingerprint(draft: dict) -> str:
    material = json.dumps(
        {k: draft.get(k) for k in ("to", "subject", "body")}, sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(material.encode()).hexdigest()


def own_name(index: SQLiteIndex) -> str | None:
    """The student's display name: the most frequent single recipient on received messages."""
    counts: dict[str, int] = {}
    for message in index.list("messages", folder="inbox"):
        who = (message.get("recipients") or "").strip()
        if who and 3 <= len(who) <= 60 and "," not in who and len(who.split()) in (2, 3, 4):
            counts[who] = counts.get(who, 0) + 1
    best = max(counts.items(), key=lambda kv: kv[1], default=None)
    return best[0] if best and best[1] >= 10 else None


def known_people(index: SQLiteIndex) -> list[str]:
    names = [c["teacher"] for c in index.list("courses") if c.get("teacher")]
    names += [m["sender"] for m in index.list("messages") if m.get("sender")]
    me = own_name(index)
    if me:
        names.append(me)
    return names


def check_recipient(index: SQLiteIndex, to: str) -> None:
    wanted = sender.name_tokens(to)
    if len(wanted) < 2 or not any(sender.name_tokens(n) == wanted for n in known_people(index)):
        raise SendRefused(
            "The recipient must be one of your teachers, someone you already exchange messages "
            "with, or yourself. Use a name exactly as it appears in your messages."
        )


def validate(index: SQLiteIndex, draft: dict) -> None:
    for field in ("to", "subject", "body"):
        if not str(draft.get(field) or "").strip():
            raise SendRefused(f"The draft has no {field}.")
    if draft.get("status") == "sent":
        raise SendRefused("This draft was already sent.")
    if len(draft["body"]) > 20000 or len(draft["subject"]) > 200:
        raise SendRefused("The message is too long.")
    check_recipient(index, draft["to"])


def preview(draft: dict) -> str:
    return f"To: {draft['to']}\nSubject: {draft['subject']}\n\n{draft['body']}"


def _approval(index: SQLiteIndex, draft_id: str) -> dict | None:
    try:
        return index.get("send_approvals", draft_id)
    except ValueError:
        return None


def request_approval(index: SQLiteIndex, draft_id: str, draft: dict) -> dict:
    record = {
        "draft_id": draft_id,
        "fingerprint": fingerprint(draft),
        "to": draft["to"],
        "subject": draft["subject"],
        "state": "pending",
        "requested_at": now(),
    }
    index.upsert("send_approvals", draft_id, record)
    return record


def decide(
    index: SQLiteIndex, draft_id: str, fingerprint_seen: str, approve: bool, via: str
) -> str:
    """Record the human's decision. The fingerprint they saw must match the current draft."""
    approval = _approval(index, draft_id)
    draft = index.get("drafts", draft_id)
    if approval is None or approval["state"] != "pending":
        raise SendRefused("There is no pending approval for this draft.")
    if fingerprint_seen != fingerprint(draft) or approval["fingerprint"] != fingerprint_seen:
        raise SendRefused("The draft changed after it was shown to you; ask again.")
    state = "approved" if approve else "denied"
    index.upsert(
        "send_approvals", draft_id, approval | {"state": state, "decided_at": now(), "via": via}
    )
    return state


def is_approved(index: SQLiteIndex, draft_id: str, draft: dict) -> bool:
    approval = _approval(index, draft_id)
    if not approval or approval["state"] != "approved":
        return False
    fresh = datetime.fromisoformat(approval["decided_at"]) + TTL > datetime.now(UTC)
    return fresh and approval["fingerprint"] == fingerprint(draft)


def _log_path(config: Config):
    return config.root / "logs" / "sends.jsonl"


def _recent_sends(config: Config) -> list[dict]:
    path = _log_path(config)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def check_limits(config: Config) -> None:
    sends = [s for s in _recent_sends(config) if s["outcome"] in ("sent", "unconfirmed")]
    today = datetime.now(UTC).date().isoformat()
    if sum(1 for s in sends if s["at"][:10] == today) >= config.max_sends_per_day:
        raise SendRefused(f"Daily limit of {config.max_sends_per_day} sent messages reached.")
    if sends:
        gap = (datetime.now(UTC) - datetime.fromisoformat(sends[-1]["at"])).total_seconds()
        if gap < config.send_min_gap_seconds:
            raise SendRefused("Too soon after the previous message; wait a minute.")


def _log(config: Config, draft_id: str, outcome: str) -> None:
    folder = config.root / "logs"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _log_path(config).open("a") as handle:  # no message text, ever
        handle.write(json.dumps({"at": now(), "draft": draft_id, "outcome": outcome}) + "\n")


async def deliver(config: Config, index: SQLiteIndex, draft_id: str, final: bool = True) -> dict:
    """Send an approved draft, once. Raises SendRefused when it was certainly not sent."""
    draft = index.get("drafts", draft_id)
    validate(index, draft)
    if not is_approved(index, draft_id, draft):
        raise SendRefused("This exact text has not been approved (or the approval expired).")
    check_limits(config)
    approval = _approval(index, draft_id) or {}
    index.upsert("send_approvals", draft_id, approval | {"state": "used", "used_at": now()})
    known = {m["id"] for m in index.list("messages", folder="sent")}
    started = time.time()
    try:
        result = await sender.compose(config, draft["to"], draft["subject"], draft["body"], final)
    except sender.SendError as error:  # raised only before the final Send: nothing was sent
        index.upsert("send_approvals", draft_id, approval)  # the approval is still usable
        raise SendRefused(str(error)) from None
    except Exception:
        _log(config, draft_id, "unconfirmed")
        index.upsert("drafts", draft_id, draft | {"status": "unconfirmed", "sent": None})
        raise SendRefused(
            "Sending was interrupted and may or may not have gone through. It will NOT be "
            "retried; check the Sent folder in Omnivox."
        ) from None
    if not final:
        index.upsert("send_approvals", draft_id, approval)
        return result
    confirmed = None
    try:
        confirmed = await sender.newest_sent(config, draft["subject"], known)
    except Exception:
        confirmed = None
    outcome = "sent" if confirmed else "unconfirmed"
    _log(config, draft_id, outcome)
    index.upsert(
        "drafts",
        draft_id,
        draft | {"status": outcome, "sent": bool(confirmed) or None, "sent_at": now()},
    )
    return result | {
        "state": outcome,
        "confirmed_in_sent_folder": bool(confirmed),
        "seconds": round(time.time() - started),
    }
