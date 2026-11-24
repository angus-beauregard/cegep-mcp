"""Course-outline data points: dated evaluations and topics found in plan/schedule documents.

Heuristic by design: every item keeps the exact source line and is flagged `heuristic` so the
consuming agent can weigh it against the portal's own evaluation and calendar data."""

import re
from datetime import UTC, datetime

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
from cegep_mcp.core.tags import fold
from cegep_mcp.scraper.parsers import stable

MONTHS = {
    "jan": 1, "janv": 1, "january": 1, "janvier": 1, "feb": 2, "fev": 2, "fevr": 2,
    "february": 2, "fevrier": 2, "mar": 3, "mars": 3, "march": 3, "apr": 4, "avr": 4,
    "april": 4, "avril": 4, "may": 5, "mai": 5, "jun": 6, "june": 6, "juin": 6, "jul": 7,
    "juil": 7, "july": 7, "juillet": 7, "aug": 8, "august": 8, "aout": 8, "sep": 9,
    "sept": 9, "september": 9, "septembre": 9, "oct": 10, "october": 10, "octobre": 10,
    "nov": 11, "november": 11, "novembre": 11, "dec": 12, "december": 12, "decembre": 12,
}  # fmt: skip
NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))
MONTH_DAY = re.compile(rf"\b({NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b")
DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:er|st|nd|rd|th)?\s+(?:de\s+)?({NAMES})\b")
ISO = re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b")
KEYWORDS = re.compile(
    r"\b(test|exam|examen|quiz|midterm|final|assignment|lab|labo|due|project|presentation|"
    r"essay|devoir|travail|remise|evaluation|assessment|deadline)\b"
)
WEEK = re.compile(r"\b(?:week|semaine)\s+(\d{1,2})\b")
RELEVANT = re.compile(r"schedule|outline|syllabus|evaluation|calendrier|plan|dates|horaire")


def frontmatter_split(markdown: str) -> str:
    if markdown.startswith("---\n") and "\n---\n" in markdown[4:]:
        return markdown.split("\n---\n", 1)[1]
    return markdown


def find_date(line: str, year: int) -> str | None:
    folded = fold(line)
    stated = re.search(r"\b(20\d\d)\b", folded)
    use_year = int(stated[1]) if stated else year
    if m := ISO.search(folded):
        return f"{m[1]}-{m[2]}-{m[3]}"
    month = day = None
    if m := MONTH_DAY.search(folded):
        month, day = MONTHS[m[1]], int(m[2])
    elif m := DAY_MONTH.search(folded):
        month, day = MONTHS[m[2]], int(m[1])
    if month and day and 1 <= day <= 31:
        try:
            return datetime(use_year, month, day).date().isoformat()
        except ValueError:
            return None
    return None


def extract(markdown: str, year: int) -> list[dict]:
    items = []
    for page_number, block in enumerate(re.split(r"\n## Page (\d+)\n", markdown)):
        for line in block.splitlines():
            clean = re.sub(r"\s+", " ", line.replace("|", " ").strip(" #*-•\t"))
            folded = fold(clean)
            if len(clean) < 6 or not KEYWORDS.search(folded):
                continue
            date = find_date(clean, year)
            if date and int(date[:4]) < year - 1:
                continue  # an old dated reference (policy, past year), not this semester's plan
            week = WEEK.search(folded)
            if not date and not week:
                continue
            weight = re.search(r"(\d{1,3}(?:\.\d+)?)\s?%", clean)
            items.append(
                {
                    "label": clean[:160],
                    "source_line": clean[:300],
                    "date": date,
                    "week": int(week[1]) if week else None,
                    "weight": float(weight[1]) if weight else None,
                    "page": page_number,
                    "confidence": "heuristic",
                }
            )
    return items


def refresh(index: SQLiteIndex, blobs: LocalBlobs, year: int | None = None) -> int:
    """Extract outline items from plan/schedule documents; replaced documents re-extract and
    items that disappear are tagged removed, like everything else."""
    year = year or datetime.now(UTC).year
    total = 0
    for doc in index.list("documents", kind="file"):
        label = f"{doc.get('title', '')} {doc.get('category', '')}"
        if not doc.get("md_path") or not (doc.get("course_plan") or RELEVANT.search(fold(label))):
            continue
        text = frontmatter_split(blobs.get(doc["md_path"]).decode("utf-8", errors="replace"))
        seen = set()
        for item in extract(text, year):
            identity = stable(doc["id"], item["source_line"])
            record = item | {
                "id": identity,
                "course_id": doc["course_id"],
                "document_id": doc["id"],
                "document_title": doc.get("title"),
                "start": item["date"],
                "title": item["label"],
            }
            index.upsert("outline_items", identity, record)
            seen.add(identity)
        index.mark_missing("outline_items", seen, document_id=doc["id"])
        total += len(seen)
    return total
