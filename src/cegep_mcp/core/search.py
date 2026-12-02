"""One search across every data stream: tags first, then full text, then document pages.

depth: "fast" (full text only), "balanced" (tags + full text), "thorough" (also document
pages and related items such as conflicting dates). Thorough is the default because a
missed source is worse than a few extra tokens."""

import re

from cegep_mcp.adapters.local.storage import SQLiteIndex
from cegep_mcp.core.tags import fold, query_terms

DEPTHS = ("fast", "balanced", "thorough")
TOKEN = re.compile(r"[^a-z0-9-]")


def _match(terms: list[str]) -> str:
    safe = [TOKEN.sub("", t) for t in terms]
    return " OR ".join(f'"{t}"*' for t in safe if t)


def _course_ids(index: SQLiteIndex, terms: list[str]) -> set[str]:
    wanted = {t for t in terms if len(t) >= 4 or "-" in t}
    found = set()
    for course in index.list("courses"):
        haystack = fold(" ".join(str(course.get(k) or "") for k in ("name", "code", "teacher")))
        if any(t in haystack for t in wanted):
            found.add(course["id"])
    return found


def search(
    index: SQLiteIndex,
    query: str,
    depth: str = "thorough",
    course: str | None = None,
    kinds: list[str] | None = None,
    k: int = 15,
) -> list[dict]:
    if depth not in DEPTHS:
        raise ValueError("depth must be fast, balanced or thorough")
    terms = query_terms(query)
    if not terms:
        return []
    hits: dict[tuple[str, str], dict] = {}

    def add(kind: str, identity: str, score: float, why: str, snippet: str | None = None) -> None:
        entry = hits.setdefault(
            (kind, identity), {"kind": kind, "id": identity, "score": 0.0, "matched_by": []}
        )
        entry["score"] += score
        if why not in entry["matched_by"]:
            entry["matched_by"].append(why)
        if snippet and not entry.get("snippet"):
            entry["snippet"] = snippet

    course_ids = {course} if course else _course_ids(index, terms)
    if depth != "fast":
        topic_tags = [f"t:{t}" for t in terms if t in index_topic_words()] + [
            f"t:{t}" for t in terms if "-" in t
        ]
        for tag in topic_tags:
            for row in index.db.execute("SELECT kind,id FROM tags WHERE tag=?", (tag,)):
                add(row["kind"], row["id"], 1.5, f"tag:{tag}")
        for cid in course_ids:
            for row in index.db.execute("SELECT kind,id FROM tags WHERE tag=?", (f"course:{cid}",)):
                add(row["kind"], row["id"], 1.5, "course")
    expression = _match(terms)
    for row in index.db.execute(
        "SELECT kind,id,course,title,body,snippet(entity_fts,4,'','',' … ',24) AS s FROM entity_fts "
        "WHERE entity_fts MATCH ? AND kind NOT IN ('study_items','study_sessions') "
        "ORDER BY rank LIMIT 200",
        (expression,),
    ):
        add(
            row["kind"],
            row["id"],
            2.0 + (1.0 if row["course"] in course_ids else 0),
            "text",
            row["s"],
        )
    pages: dict[str, list] = {}
    if depth == "thorough":
        for row in index.db.execute(
            "SELECT doc_id,page,snippet(document_chunks,5,'','',' … ',30) AS s FROM document_chunks "
            "WHERE document_chunks MATCH ? ORDER BY rank LIMIT 100",
            (expression,),
        ):
            seen_pages = pages.setdefault(row["doc_id"], [])
            if len(seen_pages) < 3:  # one strong hit; extra pages add a little, never a flood
                add(
                    "documents",
                    row["doc_id"],
                    1.5 if not seen_pages else 0.1,
                    f"page:{row['page']}",
                    row["s"],
                )
                seen_pages.append(row["page"])
    ranked = sorted(hits.values(), key=lambda h: -h["score"])
    if kinds:
        ranked = [h for h in ranked if h["kind"] in kinds]
    results = []
    for hit in ranked:
        try:
            record = index.get(hit["kind"], hit["id"])
        except ValueError:
            continue
        if course and record.get("course_id") not in (course, None) and hit["kind"] != "courses":
            continue
        results.append(hit | provenance(index, hit["kind"], hit["id"], record))
        if len(results) >= k:
            break
    if depth == "thorough":
        for hit in list(results[:5]):
            for other in related(index, hit["kind"], hit["id"]):
                if not any(r["kind"] == other["kind"] and r["id"] == other["id"] for r in results):
                    results.append(other | {"matched_by": ["related"], "score": 0.5})
    return results


def index_topic_words() -> frozenset[str]:
    from cegep_mcp.core.tags import TOPIC_WORDS

    return TOPIC_WORDS


def provenance(index: SQLiteIndex, kind: str, identity: str, record: dict) -> dict:
    row = index.db.execute(
        "SELECT version,first_seen,last_seen,state FROM entities WHERE kind=? AND id=?",
        (kind, identity),
    ).fetchone()
    title = record.get("title") or record.get("subject") or record.get("name") or record.get("text")
    return {
        "title": str(title or "")[:140],
        "course_id": record.get("course_id"),
        "date": record.get("due_date") or record.get("date") or record.get("posted_at"),
        "record_state": "removed" if row and row["state"] == "removed" else "active",
        "provenance": {
            "stream": kind,
            "version": row["version"] if row else None,
            "first_seen": row["first_seen"] if row else None,
            "last_seen": row["last_seen"] if row else None,
        },
    }


DATED = ("evaluations", "calendar_events", "outline_items")


def related(index: SQLiteIndex, kind: str, identity: str) -> list[dict]:
    """Other data points about the same thing (same course, overlapping title words), so a
    consumer sees disagreements such as two different dates for one test."""
    try:
        record = index.get(kind, identity)
    except ValueError:
        return []
    title = fold(str(record.get("title") or record.get("label") or record.get("subject") or ""))
    key = set(re.findall(r"[a-z0-9]+", title)) - {"the", "of", "and", "de", "la", "le"}
    numbers = {w for w in key if w.isdigit()}
    result: list[dict] = []
    if not key or not record.get("course_id"):
        return result
    for other_kind in DATED:
        for other in index.list(other_kind, include_removed=True, course_id=record["course_id"]):
            if (other_kind, other["id"]) == (kind, identity):
                continue
            other_title = fold(str(other.get("title") or other.get("label") or ""))
            other_key = set(re.findall(r"[a-z0-9]+", other_title))
            words_shared = (key & other_key) - numbers
            if words_shared and (not numbers or numbers & other_key):
                entry = provenance(index, other_kind, other["id"], other)
                result.append({"kind": other_kind, "id": other["id"]} | entry)
    return result[:6]
