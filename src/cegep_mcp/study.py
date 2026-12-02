"""Validation and local storage for structured study text."""

import re
from datetime import date
from uuid import uuid4

from cegep_mcp.adapters.local.storage import STUDY_KINDS, SQLiteIndex, now
from cegep_mcp.core.budget import text_chunks

MAX_ITEMS = 10
MAX_CONTENT = 64_000
ITEM_TYPES = frozenset(
    (
        "notes",
        "reference",
        "worksheet_blank",
        "worksheet_own",
        "graded_test",
        "quiz_graded",
        "session_summary",
        "other",
    )
)
TEACHER = frozenset({"teacher_provided", "teacher_graded"})
PROVENANCE = TEACHER | {"own_notes", "own_unverified", "claude_inferred"}
CONFIDENCE = frozenset({"high", "low"})
LANES = frozenset({"fact", "context"})

FIELDS = (
    "course",
    "title",
    "item_type",
    "content_text",
    "tags",
    "provenance",
    "confidence",
    "source",
    "occurred_on",
    "graded_breakdown",
    "section_scores",
    "total_score",
    "attachments",
)
MARKS = ("marks_earned", "marks_possible")
QUESTION_DETAILS = {"topic": 80, "technique": 80, "what_went_wrong": 240, "correction": 240}
PUBLIC_FIELDS = (
    "id",
    "kind",
    "course",
    "title",
    "item_type",
    "provenance",
    "confidence",
    "occurred_on",
    "created_at",
    "version",
    "supersedes",
    "session_id",
)


def lane(record: dict) -> str:
    return (
        "fact" if record["provenance"] in TEACHER and record["confidence"] == "high" else "context"
    )


def _object(value: object, allowed: set[str], label: str) -> dict:
    if not isinstance(value, dict) or value.keys() - allowed:
        raise ValueError(f"{label} must be an object with only supported fields")
    return value


def _text(value: object, label: str, limit: int, *, multiline: bool = False) -> str:
    controls = (
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]" if multiline else r"[\x00-\x1f\ud800-\udfff]"
    )
    if not isinstance(value, str) or re.search(controls, value):
        raise ValueError(f"{label} must be text without unsupported control characters")
    if not value.strip() or len(value.encode()) > limit:
        raise ValueError(f"{label} must be 1 to {limit} UTF-8 bytes")
    return value if multiline else value.strip()


def _choice(value: object, choices: frozenset[str], label: str) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{label} must be one of: {', '.join(sorted(choices))}")
    return value


def _array(value: object, label: str, limit: int) -> list:
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"{label} must be a list with at most {limit} entries")
    return value


def _tags(value: object) -> list[str]:
    return list(dict.fromkeys(_text(tag, "tag", 64) for tag in _array(value, "tags", 12)))


def _score(entry: dict) -> dict:
    earned, possible = (entry.get(key) for key in MARKS)
    if (
        isinstance(earned, bool)
        or isinstance(possible, bool)
        or not isinstance(earned, (int, float))
        or not isinstance(possible, (int, float))
        or not (0 <= earned <= possible <= 1_000_000 and possible > 0)
    ):
        raise ValueError(
            "Scores require 0 <= marks_earned <= marks_possible, with 0 < marks_possible <= 1000000"
        )
    return dict(zip(MARKS, (earned, possible), strict=True))


def _scored_entries(
    value: object, label: str, identifier: str, details: dict[str, int], limit: int
) -> list[dict]:
    entries = []
    for value_entry in _array(value, label, limit):
        entry = _object(value_entry, {*MARKS, identifier, *details}, label)
        entries.append(
            {identifier: _text(entry.get(identifier), identifier, 80)}
            | _score(entry)
            | {
                key: _text(entry[key], key, size, multiline=True)
                for key, size in details.items()
                if entry.get(key) is not None
            }
        )
    return entries


def _courses(index: SQLiteIndex, value: object) -> tuple[str, set[str]]:
    """Return the canonical course and any unambiguous aliases for earlier records."""
    course = _text(value, "course", 160)
    known = index.list("courses", include_removed=True)
    exact = next((row for row in known if row["id"] == course), None)
    code = exact.get("code") if exact else course
    matches = [
        row["id"] for row in known if code and (row.get("code") or "").casefold() == code.casefold()
    ]
    canonical = exact["id"] if exact else matches[0] if len(matches) == 1 else course
    aliases = {canonical.casefold()}
    if code and len(matches) == 1 and matches[0] == canonical:
        aliases.add(code.casefold())
    return canonical, aliases


def _validate(index: SQLiteIndex, data: dict, *, session: bool) -> dict:
    provenance = _choice(
        data.get("provenance", "claude_inferred" if session else None),
        PROVENANCE - TEACHER if session else PROVENANCE,
        "provenance",
    )
    confidence = _choice(data.get("confidence"), CONFIDENCE, "confidence")
    item_types = frozenset({"session_summary"}) if session else ITEM_TYPES
    item_type = _choice(
        data.get("item_type", "session_summary" if session else None), item_types, "item_type"
    )
    occurred_on = data.get("occurred_on")
    if occurred_on is not None:
        if not isinstance(occurred_on, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", occurred_on
        ):
            raise ValueError("occurred_on must be a date in YYYY-MM-DD format")
        try:
            date.fromisoformat(occurred_on)
        except ValueError:
            raise ValueError("occurred_on must be a valid calendar date") from None
    record: dict = {
        "course": _courses(index, data.get("course"))[0],
        "title": _text(data.get("title"), "title", 160),
        "item_type": item_type,
        "content_text": _text(
            data.get("content_text"), "content_text", MAX_CONTENT, multiline=True
        ),
        "tags": _tags(data.get("tags", [])),
        "provenance": provenance,
        "confidence": confidence,
        "source": _text(data.get("source"), "source", 160),
        "occurred_on": occurred_on,
        "attachments": _array(data.get("attachments", []), "attachments", 0),
    }
    if "lane" in data and data["lane"] != lane(record):
        raise ValueError("lane claim conflicts with provenance and confidence")
    if any(
        data.get(key) is not None for key in ("graded_breakdown", "section_scores", "total_score")
    ):
        if provenance != "teacher_graded":
            raise ValueError("Graded breakdown and scores require teacher_graded provenance")
        if data.get("graded_breakdown") is not None:
            record["graded_breakdown"] = _scored_entries(
                data["graded_breakdown"], "graded_breakdown", "question", QUESTION_DETAILS, 100
            )
        if data.get("section_scores") is not None:
            record["section_scores"] = _scored_entries(
                data["section_scores"], "section_scores", "section", {}, 30
            )
        if data.get("total_score") is not None:
            record["total_score"] = _score(_object(data["total_score"], set(MARKS), "total_score"))
    return record


def _input(value: object) -> dict:
    return _object(value, {*FIELDS, "lane"}, "Study record")


def _receipt(kind: str, record: dict) -> dict:
    return {
        "id": record["id"],
        "kind": kind,
        "provenance": record["provenance"],
        "confidence": record["confidence"],
        "lane": lane(record),
    }


def save(index: SQLiteIndex, items: list, session: dict | None = None) -> list[dict]:
    _array(items, "items", MAX_ITEMS)
    if not items and session is None:
        raise ValueError("Provide at least one item or a session summary")
    entries: list[tuple[str, dict]] = []
    session_id = str(uuid4()) if session is not None else None
    created_at = now()
    with index.study_transaction():
        if session is not None:
            record = _validate(index, _input(session), session=True)
            entries.append(("study_sessions", record | {"id": session_id}))
        for item in items:
            record = _validate(index, _input(item), session=False)
            entries.append(("study_items", record | {"id": str(uuid4()), "session_id": session_id}))
        for kind, record in entries:
            index.write_study_record(
                kind, record | {"created_at": created_at, "version": 1, "supersedes": None}
            )
    return [_receipt(kind, record) for kind, record in entries]


def _get(index: SQLiteIndex, identity: str) -> tuple[str, dict]:
    for kind in sorted(STUDY_KINDS):
        try:
            return kind, index.get(kind, identity)
        except ValueError:
            continue
    raise ValueError("Study item not found")


def update(index: SQLiteIndex, identity: str, changes: dict) -> dict:
    changes = _input(changes)
    if not changes.keys() - {"lane"}:
        raise ValueError("Provide at least one editable study field")
    with index.study_transaction():
        kind, current = _get(index, identity)
        if current.get("record_state") == "removed":
            raise ValueError("Cannot update a removed study item")
        data = {key: current[key] for key in FIELDS if key in current} | changes
        version = current["version"]
        record = (
            {key: value for key, value in current.items() if key not in FIELDS}
            | _validate(index, data, session=kind == "study_sessions")
            | {"version": version + 1, "supersedes": version}
        )
        index.write_study_record(kind, record)
    return _receipt(kind, record) | {"version": record["version"], "supersedes": version}


def remove(index: SQLiteIndex, identity: str) -> dict:
    with index.study_transaction():
        kind, record = _get(index, identity)
        removed_at = index.remove_study_record(kind, record)
    return _receipt(kind, record) | {"record_state": "removed", "removed_at": removed_at}


def _metadata(record: dict) -> dict:
    return {key: record.get(key) for key in PUBLIC_FIELDS} | {
        "lane": lane(record),
        "record_state": record.get("record_state", "active"),
    }


def listings(
    index: SQLiteIndex,
    course: str | None = None,
    lane_filter: str | None = None,
    tags: list[str] | None = None,
    query: str | None = None,
) -> list[dict]:
    aliases = _courses(index, course)[1] if course is not None else None
    if lane_filter is not None:
        _choice(lane_filter, LANES, "lane")
    wanted = {tag.casefold() for tag in _tags(tags if tags is not None else [])}
    expression = None
    if query is not None:
        query = _text(query, "query", 500)
        expression = '"' + query.replace('"', '""') + '"'
    return [
        _metadata(record) | ({"snippet": record["snippet"]} if query is not None else {})
        for record in index.study_records(expression)
        if (aliases is None or record["course"].casefold() in aliases)
        and (lane_filter is None or lane(record) == lane_filter)
        and wanted.issubset(tag.casefold() for tag in record["tags"])
    ]


def _parts(kind: str, record: dict) -> list[dict]:
    common = _receipt(kind, record) | {"version": record["version"]}
    result = [
        _metadata(record | {"kind": kind})
        | {
            "part": "metadata",
            "source": record["source"],
            "attachments": record["attachments"],
            "removed_at": record.get("removed_at"),
            "total_score": record.get("total_score"),
        }
    ]
    result.append(common | {"part": "tags", "tags": record["tags"]})
    result.extend(
        common | {"part": "content_text"} | chunk
        for chunk in text_chunks(record["content_text"], size=750)
    )
    for field in ("graded_breakdown", "section_scores"):
        result.extend(common | {"part": field, "entry": entry} for entry in record.get(field, []))
    return result


def get(index: SQLiteIndex, identity: str) -> list[dict]:
    kind, record = _get(index, identity)
    return _parts(kind, record)


def history(index: SQLiteIndex, kind: str, identity: str) -> list[dict]:
    result = []
    for observed in index.history(kind, identity):
        data = observed["data"]
        if observed["tag"] == "removed":
            data |= {
                "record_state": "removed",
                "removed_at": index.get(kind, identity)["removed_at"],
            }
        metadata = {key: observed[key] for key in ("tag", "observed_at", "superseded_at")}
        parts = _parts(kind, data)
        parts[0].update(metadata)
        result.extend(parts)
    return result
