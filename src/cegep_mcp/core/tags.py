"""Deterministic tags and searchable text derived from stored records (no I/O)."""

import re
import unicodedata

STOP = frozenset(
    "a an and are as at be but by for from has have i in is it me my of on or our that the "
    "this to was what when where which who with you your le la les un une des du de et en au "
    "aux est pour par sur que qui dans how do does about tell show find any all new".split()
)
# Words worth a tag on their own; the portal's own spelling is kept elsewhere untouched.
TOPIC_WORDS = frozenset(
    "test exam examen quiz midterm final lab labo assignment homework devoir practice pratique "
    "outline plan slides lecture notes solution solutions review revision project essay "
    "presentation reading readings syllabus schedule video".split()
)


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", fold(text)) if w not in STOP and len(w) > 1]


def query_terms(text: str) -> list[str]:
    """Search terms: words plus 'test 2' style pairs joined as test-2."""
    plain = re.findall(r"[a-z0-9]+", fold(text))
    terms = [w for w in plain if w not in STOP and len(w) > 1]
    for first, second in zip(plain, plain[1:], strict=False):
        if first in TOPIC_WORDS and second.isdigit():
            terms.append(f"{first}-{second}")
    return list(dict.fromkeys(terms))


def searchable_text(kind: str, record: dict) -> tuple[str, str]:
    """(title, body) used for full-text search across every stream."""
    get = record.get
    parts = {
        "messages": (get("subject"), [get("sender"), get("recipients"), get("body")]),
        "news_items": (get("title"), [get("body")]),
        "evaluations": (get("title"), [get("instructions"), get("status")]),
        "calendar_events": (get("title"), [get("type"), get("class_label")]),
        "documents": (
            get("title"),
            [get("description"), get("category"), get("original_name"), get("external_url")],
        ),
        "grades": (get("title"), [get("category")]),
        "courses": (get("name"), [get("code"), get("teacher"), get("description")]),
        "whats_new_items": (get("text"), [get("service")]),
        "outline_items": (get("label"), [get("document_title"), get("source_line")]),
        "schedule_items": (get("title"), []),
    }.get(kind)
    if parts is None:
        return "", ""
    title, rest = parts
    return str(title or ""), " ".join(str(x) for x in rest if x)


def derive_tags(kind: str, record: dict, course_code: str | None = None) -> set[str]:
    title, body = searchable_text(kind, record)
    tags = {f"kind:{kind}"}
    if record.get("course_id"):
        tags.add(f"course:{record['course_id']}")
    if course_code:
        tags.add(f"code:{course_code.lower()}")
    if record.get("category"):
        tags.add("category:" + "-".join(words(str(record["category"]))))
    if record.get("course_plan"):
        tags |= {"t:outline", "t:plan"}
    if record.get("type"):
        tags.add("type:" + "-".join(words(str(record["type"]))))
    if record.get("folder"):
        tags.add(f"folder:{record['folder']}")
    tokens = re.findall(r"[a-z0-9]+", fold(title + " " + str(record.get("category") or "")))
    for word in tokens:
        if word in TOPIC_WORDS:
            tags.add(f"t:{word}")
    for first, second in zip(tokens, tokens[1:], strict=False):
        if first in TOPIC_WORDS and second.isdigit():
            tags.add(f"t:{first}-{second}")
    if record.get("record_state") == "removed":
        tags.add("state:removed")
    return tags
