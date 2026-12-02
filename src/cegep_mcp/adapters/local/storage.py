"""Private SQLite index and traversal-safe filesystem blobs."""

from __future__ import annotations

import builtins
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

STUDY_KINDS = frozenset({"study_items", "study_sessions"})
KINDS = STUDY_KINDS | frozenset(
    (
        "courses",
        "evaluations",
        "grades",
        "schedule_items",
        "calendar_events",
        "documents",
        "messages",
        "drafts",
        "news_items",
        "whats_new_items",
        "portal_counts",
        "outline_items",
        "staged_files",
        "send_approvals",
        "status",
    )
)


def _clip(value: object, limit: int = 160) -> object:
    return value[:limit] + "…" if isinstance(value, str) and len(value) > limit else value


def now() -> str:
    return datetime.now(UTC).isoformat()


class LocalBlobs:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Invalid blob key")
        return path

    def put(self, key: str, data: bytes) -> str:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.chmod(0o600)
        temporary.replace(path)
        return key

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()


RESERVED = ("record_state", "removed_at")


def _diff(old: dict, new: dict) -> dict:
    keys = sorted(set(old) | set(new))
    return {k: [old.get(k), new.get(k)] for k in keys if old.get(k) != new.get(k)}


class SQLiteIndex:
    """Versioned entity store: nothing is deleted, only tagged removed or superseded."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS entities (
          kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
          sha256 TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(kind,id));
        CREATE TABLE IF NOT EXISTS change_events (
          seq INTEGER PRIMARY KEY, type TEXT, entity TEXT, entity_id TEXT,
          old TEXT, new TEXT, detected_at TEXT);
        CREATE TABLE IF NOT EXISTS entity_versions (
          kind TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
          data TEXT NOT NULL, sha256 TEXT NOT NULL, observed_at TEXT NOT NULL,
          superseded_at TEXT, PRIMARY KEY(kind,id,version));
        CREATE TABLE IF NOT EXISTS tags (
          kind TEXT NOT NULL, id TEXT NOT NULL, tag TEXT NOT NULL,
          PRIMARY KEY(kind,id,tag));
        CREATE INDEX IF NOT EXISTS tags_by_tag ON tags(tag);
        CREATE TABLE IF NOT EXISTS consumers (
          name TEXT PRIMARY KEY, last_seq INTEGER NOT NULL, updated_at TEXT NOT NULL);
        CREATE VIRTUAL TABLE IF NOT EXISTS entity_fts USING fts5(
          kind UNINDEXED, id UNINDEXED, course UNINDEXED, title, body);
        CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks USING fts5(
          doc_id UNINDEXED, course UNINDEXED, category UNINDEXED,
          page UNINDEXED, heading, text);
        """)
        self._migrate()
        path.chmod(0o600)

    def _migrate(self) -> None:
        def columns(table: str) -> set[str]:
            return {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}

        with self.db:
            have = columns("entities")
            for name, ddl in (
                ("state", "state TEXT NOT NULL DEFAULT 'active'"),
                ("version", "version INTEGER NOT NULL DEFAULT 1"),
                ("first_seen", "first_seen TEXT"),
                ("last_seen", "last_seen TEXT"),
                ("removed_at", "removed_at TEXT"),
            ):
                if name not in have:
                    self.db.execute(f"ALTER TABLE entities ADD COLUMN {ddl}")
            if "fields" not in columns("change_events"):
                self.db.execute("ALTER TABLE change_events ADD COLUMN fields TEXT")
            self.db.execute(
                "UPDATE entities SET first_seen=COALESCE(first_seen,updated_at),"
                " last_seen=COALESCE(last_seen,updated_at)"
            )
            self.db.execute(
                "INSERT INTO entity_versions(kind,id,version,data,sha256,observed_at)"
                " SELECT kind,id,version,data,sha256,updated_at FROM entities e"
                " WHERE kind!='status' AND NOT EXISTS ("
                "SELECT 1 FROM entity_versions v WHERE v.kind=e.kind AND v.id=e.id)"
            )

    def rebuild_derived(self) -> dict:
        """Recompute tags and the cross-stream full-text table from stored records.

        Derived data only: safe to run any time, and removed items stay searchable (tagged)."""
        from cegep_mcp.core.tags import derive_tags, searchable_text

        courses = {c["id"]: c for c in self.list("courses")}
        count = 0
        with self.db:
            self.db.execute("DELETE FROM tags")
            self.db.execute("DELETE FROM entity_fts")
            for kind in sorted(
                KINDS - {"status", "drafts", "portal_counts", "staged_files", "send_approvals"}
            ):
                for record in self.list(kind, include_removed=True):
                    if kind in STUDY_KINDS:
                        self._index_study_record(kind, record)
                        count += 1
                        continue
                    course = courses.get(record.get("course_id") or "", {})
                    if kind == "courses":
                        course = record
                    for tag in derive_tags(kind, record, course.get("code")):
                        self.db.execute(
                            "INSERT OR IGNORE INTO tags VALUES (?,?,?)", (kind, record["id"], tag)
                        )
                    title, body = searchable_text(kind, record)
                    self.db.execute(
                        "INSERT INTO entity_fts VALUES (?,?,?,?,?)",
                        (kind, record["id"], record.get("course_id") or "", title, body),
                    )
                    count += 1
        return {"items": count}

    def tags_of(self, kind: str, identity: str) -> builtins.list[str]:
        return [
            r["tag"]
            for r in self.db.execute(
                "SELECT tag FROM tags WHERE kind=? AND id=? ORDER BY tag", (kind, identity)
            )
        ]

    def cursor(self, consumer: str) -> int:
        row = self.db.execute("SELECT last_seq FROM consumers WHERE name=?", (consumer,)).fetchone()
        return row["last_seq"] if row else 0

    def ack(self, consumer: str, seq: int) -> int:
        """Remember how far a consumer has read; cursors only move forward."""
        seq = max(seq, self.cursor(consumer))
        with self.db:
            self.db.execute(
                "INSERT INTO consumers VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET "
                "last_seq=excluded.last_seq, updated_at=excluded.updated_at",
                (consumer, seq, now()),
            )
        return seq

    def _event(self, kind: str, identity: str, type_: str, old, new, fields, ts: str) -> None:
        if kind in STUDY_KINDS:
            return  # Study text stays in the dedicated tools and history.
        self.db.execute(
            "INSERT INTO change_events(type,entity,entity_id,old,new,detected_at,fields)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                type_,
                kind,
                identity,
                old,
                new,
                ts,
                json.dumps(fields, ensure_ascii=False, sort_keys=True) if fields else None,
            ),
        )

    @contextmanager
    def study_transaction(self) -> Iterator[None]:
        # Reserve the writer before reading the current version, even across processes.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    def upsert(self, kind: str, identity: str, data: dict) -> bool:
        with self.db:
            return self._upsert(kind, identity, data)

    def write_study_record(self, kind: str, record: dict) -> None:
        """Write the entity, version and FTS row inside a study transaction."""
        if kind not in STUDY_KINDS or not self.db.in_transaction:
            raise RuntimeError("Study records require a study transaction")
        if self._upsert(kind, record["id"], record):
            self._delete_study_fts(kind, record["id"])
            self._index_study_record(kind, record)

    def _upsert(self, kind: str, identity: str, data: dict) -> bool:
        if kind not in KINDS:
            raise ValueError("Unknown entity kind")
        clean = {k: v for k, v in data.items() if k not in RESERVED}
        payload = json.dumps(dict(clean, id=identity), sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        ts = now()
        row = self.db.execute(
            "SELECT data,sha256,state,version FROM entities WHERE kind=? AND id=?",
            (kind, identity),
        ).fetchone()
        tracked = kind != "status"
        if row is None:
            self.db.execute(
                "INSERT INTO entities(kind,id,data,sha256,updated_at,state,version,"
                "first_seen,last_seen) VALUES (?,?,?,?,?, 'active',1,?,?)",
                (kind, identity, payload, digest, ts, ts, ts),
            )
            if tracked:
                self.db.execute(
                    "INSERT INTO entity_versions(kind,id,version,data,sha256,observed_at)"
                    " VALUES (?,?,1,?,?,?)",
                    (kind, identity, payload, digest, ts),
                )
                self._event(kind, identity, "created", None, payload, None, ts)
            return True
        changed = row["sha256"] != digest
        restored = row["state"] == "removed"
        if not changed and not restored:
            self.db.execute(
                "UPDATE entities SET last_seen=? WHERE kind=? AND id=?", (ts, kind, identity)
            )
            return False
        version = row["version"] + (1 if changed else 0)
        self.db.execute(
            "UPDATE entities SET data=?,sha256=?,updated_at=?,state='active',"
            "removed_at=NULL,version=?,last_seen=? WHERE kind=? AND id=?",
            (payload, digest, ts, version, ts, kind, identity),
        )
        if tracked:
            if changed:
                self.db.execute(
                    "UPDATE entity_versions SET superseded_at=? WHERE kind=? AND id=?"
                    " AND superseded_at IS NULL",
                    (ts, kind, identity),
                )
                self.db.execute(
                    "INSERT INTO entity_versions(kind,id,version,data,sha256,observed_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (kind, identity, version, payload, digest, ts),
                )
            fields = (
                _diff(json.loads(row["data"]), json.loads(payload))
                if changed and kind not in STUDY_KINDS
                else None
            )
            self._event(
                kind,
                identity,
                "restored" if restored else "updated",
                row["data"],
                payload,
                fields,
                ts,
            )
        return True

    def mark_missing(self, kind: str, seen: builtins.set[str], **scope: Any) -> builtins.list[str]:
        """Tombstone active items in `scope` absent from a complete listing."""
        removed = []
        ts = now()
        for item in self.list(kind, **scope):
            if item["id"] in seen:
                continue
            with self.db:
                self.db.execute(
                    "UPDATE entities SET state='removed',removed_at=? WHERE kind=? AND id=?",
                    (ts, kind, item["id"]),
                )
                self._event(kind, item["id"], "removed", json.dumps(item), None, None, ts)
            removed.append(item["id"])
        return removed

    def history(self, kind: str, identity: str) -> builtins.list[dict]:
        state = self.db.execute(
            "SELECT state FROM entities WHERE kind=? AND id=?", (kind, identity)
        ).fetchone()
        if not state:
            raise ValueError("Item not found")
        rows = self.db.execute(
            "SELECT version,data,observed_at,superseded_at FROM entity_versions"
            " WHERE kind=? AND id=? ORDER BY version",
            (kind, identity),
        ).fetchall()
        result = []
        for row in rows:
            if row["superseded_at"]:
                tag = "superseded"
            else:
                tag = "removed" if state["state"] == "removed" else "current"
            result.append(
                {
                    "version": row["version"],
                    "tag": tag,
                    "observed_at": row["observed_at"],
                    "superseded_at": row["superseded_at"],
                    "data": json.loads(row["data"]),
                }
            )
        return result

    def get(self, kind: str, identity: str) -> dict:
        row = self.db.execute(
            "SELECT data,state,removed_at FROM entities WHERE kind=? AND id=?", (kind, identity)
        ).fetchone()
        if not row:
            raise ValueError("Item not found")
        return self._load(row)

    @staticmethod
    def _load(row: sqlite3.Row) -> dict:
        data = json.loads(row["data"])
        if row["state"] == "removed":
            data["record_state"] = "removed"
            data["removed_at"] = row["removed_at"]
        return data

    def list(
        self, kind: str, /, include_removed: bool = False, **filters: Any
    ) -> builtins.list[dict]:
        rows = self.db.execute(
            "SELECT data,state,removed_at FROM entities WHERE kind=?"
            + ("" if include_removed else " AND state='active'")
            + " ORDER BY id",
            (kind,),
        ).fetchall()
        result = []
        for row in rows:
            data = self._load(row)
            if all(data.get(k) == v for k, v in filters.items() if v is not None):
                result.append(data)
        return result

    def _delete_study_fts(self, kind: str, identity: str) -> None:
        self.db.execute("DELETE FROM entity_fts WHERE kind=? AND id=?", (kind, identity))

    def _index_study_record(self, kind: str, record: dict) -> None:
        if record.get("record_state") != "removed":
            self.db.execute(
                "INSERT INTO entity_fts VALUES (?,?,?,?,?)",
                (kind, record["id"], record["course"], record["title"], record["content_text"]),
            )

    def remove_study_record(self, kind: str, record: dict) -> str:
        if kind not in STUDY_KINDS or not self.db.in_transaction:
            raise RuntimeError("Study records require a study transaction")
        identity = record["id"]
        removed_at = record.get("removed_at") or now()
        self.db.execute(
            "UPDATE entities SET state='removed',removed_at=? WHERE kind=? AND id=?",
            (removed_at, kind, identity),
        )
        self._delete_study_fts(kind, identity)
        return removed_at

    def study_records(self, expression: str | None = None) -> builtins.list[dict]:
        """Current active study rows, newest first or in FTS rank order."""
        kinds = "e.kind IN ('study_items','study_sessions') AND e.state='active'"
        newest = "e.first_seen DESC,e.id"
        fields = (
            "e.kind,e.state,e.removed_at,"
            "json_remove(e.data,'$.content_text','$.graded_breakdown','$.section_scores') AS data"
        )
        if expression is None:
            rows = self.db.execute(
                f"SELECT {fields} FROM entities e WHERE {kinds} ORDER BY {newest}"
            )
        else:
            rows = self.db.execute(
                f"SELECT {fields},"
                " snippet(entity_fts,4,'','',' … ',20) AS snippet"
                " FROM entity_fts JOIN entities e USING(kind,id)"
                f" WHERE entity_fts MATCH ? AND {kinds} ORDER BY rank,{newest}",
                (expression,),
            )
        return [
            self._load(row)
            | {"kind": row["kind"]}
            | ({"snippet": row["snippet"][:160]} if expression is not None else {})
            for row in rows
        ]

    def delete_draft(self, identity: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM entities WHERE kind='drafts' AND id=?", (identity,))
            self.db.execute("DELETE FROM entity_versions WHERE kind='drafts' AND id=?", (identity,))

    def changes(self, since: str) -> builtins.list[dict]:
        return self._changes("detected_at>?", since)

    def changes_after(self, seq: int) -> builtins.list[dict]:
        return self._changes("seq>?", seq)

    def _changes(self, where: str, value: object) -> builtins.list[dict]:
        events = []
        for r in self.db.execute(
            "SELECT seq,type,entity,entity_id,detected_at,fields FROM change_events"
            f" WHERE {where} ORDER BY seq",
            (value,),
        ):
            event = {k: r[k] for k in ("seq", "type", "entity", "entity_id", "detected_at")}
            if r["fields"]:
                event["changed"] = {
                    name: [_clip(old), _clip(new)]
                    for name, (old, new) in json.loads(r["fields"]).items()
                }
            events.append(event)
        return events

    def search(
        self, query: str, course: str | None = None, category: str | None = None, k: int = 10
    ) -> builtins.list[dict]:
        if not query.strip():
            return []
        literal = '"' + query.replace('"', '""') + '"'
        return [
            dict(r)
            for r in self.db.execute(
                """SELECT doc_id,course,category,page,heading,
          snippet(document_chunks,5,'','', ' … ',40) AS snippet FROM document_chunks
          WHERE document_chunks MATCH ? AND (? IS NULL OR course=?)
          AND (? IS NULL OR category=?) ORDER BY rank LIMIT ?""",
                (literal, course, course, category, category, min(max(k, 1), 30)),
            )
        ]
