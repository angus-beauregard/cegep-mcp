"""Local drafts and assignment staging. Nothing here ever reaches Omnivox: drafts are text the
student copies out themselves, and staged assignment files stay in a local folder."""

import base64
import hashlib
import re

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex, now
from cegep_mcp.core.tags import fold

MAX_DRAFT = 100_000
MAX_FILE = 20 * 1024 * 1024


def resolve_course(index: SQLiteIndex, text: str) -> dict:
    """A course from its id, code or part of its name; ambiguous or unknown is an error."""
    wanted = fold(text)
    courses = index.list("courses")
    exact = [c for c in courses if c["id"] == text]
    if exact:
        return exact[0]
    found = [c for c in courses if wanted and wanted in fold(f"{c.get('name')} {c.get('code')}")]
    if len(found) != 1:
        raise ValueError(f"{'No' if not found else 'Several'} courses match; use list_courses")
    return found[0]


def new_draft(index: SQLiteIndex, identity: str, fields: dict) -> dict:
    body = fields.get("body", "")
    if not body.strip() or len(body.encode()) > MAX_DRAFT:
        raise ValueError("Draft body must be 1 to 100000 bytes")
    record = {"status": "draft", "created_at": now(), "sent": False} | fields
    index.upsert("drafts", identity, record)
    return record


def reply_fields(index: SQLiteIndex, message_id: str, body: str) -> dict:
    message = index.get("messages", message_id)
    subject = str(message.get("subject") or "")
    return {
        "type": "reply",
        "message_id": message_id,
        "to": message.get("sender"),
        "subject": subject if re.match(r"(?i)re:", subject) else f"RE: {subject}",
        "body": body,
    }


def message_fields(
    index: SQLiteIndex, course: str, body: str, subject: str, to: str | None
) -> dict:
    found = resolve_course(index, course)
    return {
        "type": "new",
        "course_id": found["id"],
        "course": found.get("name"),
        "to": to or found.get("teacher"),
        "subject": subject,
        "body": body,
    }


def safe_part(name: str, limit: int = 80) -> str:
    cleaned = re.sub(r"[^\w .()+-]", "_", name, flags=re.UNICODE).strip(" .")
    return (cleaned or "file")[:limit]


def stage_file(
    index: SQLiteIndex,
    blobs: LocalBlobs,
    evaluation_id: str,
    filename: str,
    text: str | None = None,
    content_base64: str | None = None,
) -> dict:
    """Save a work file for an assignment in a local folder. Never overwrites: each save is a
    new numbered version. There is no upload path anywhere in this program."""
    evaluation = index.get("evaluations", evaluation_id)
    if (text is None) == (content_base64 is None):
        raise ValueError("Provide exactly one of text or content_base64")
    data = (
        text.encode() if text is not None else base64.b64decode(content_base64 or "", validate=True)
    )
    if not data or len(data) > MAX_FILE:
        raise ValueError("File must be 1 byte to 20 MB")
    course = next((c for c in index.list("courses") if c["id"] == evaluation["course_id"]), {})
    folder = f"assignments/{safe_part(str(course.get('code') or 'course'))}/{safe_part(evaluation['title'])}"
    existing = [
        r
        for r in index.list("staged_files", evaluation_id=evaluation_id)
        if r["filename"] == filename
    ]
    version = len(existing) + 1
    stem, dot, extension = safe_part(filename).rpartition(".")
    leaf = f"{stem or extension} v{version}{dot}{extension if stem else ''}"
    key = f"{folder}/{leaf}"
    blobs.put(key, data)
    digest = hashlib.sha256(data).hexdigest()
    record = {
        "evaluation_id": evaluation_id,
        "course_id": evaluation["course_id"],
        "filename": filename,
        "version": version,
        "sha256": digest,
        "size": len(data),
        "path": str(blobs.path(key)),
        "saved_at": now(),
        "uploaded": False,
    }
    index.upsert("staged_files", f"{evaluation_id}:{filename}:{version}", record)
    return record
