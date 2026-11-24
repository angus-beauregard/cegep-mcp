"""Private calendar feeds with stable event identities."""

import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event

from cegep_mcp.adapters.local.storage import SQLiteIndex

FEEDS = {"academic": "Classes, tests and assignments", "campus": "Campus, clubs and scholarships"}
KINDS = ("evaluations", "schedule_items", "calendar_events", "outline_items")


def _parse_date(value: str, zone: ZoneInfo) -> date | datetime:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed


def build_calendar(
    index: SQLiteIndex, feed: str = "academic", timezone_name: str = "America/Montreal"
) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//cegep-mcp//Local student calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", FEEDS[feed])
    zone = ZoneInfo(timezone_name)
    courses = {c["id"]: str(c.get("name") or "").title() for c in index.list("courses")}

    for kind in KINDS:
        for row in index.list(kind):
            if row.get("calendar_feed", "academic") != feed:
                continue
            if row.get("review_state", "official") not in {"official", "confirmed"}:
                continue
            start = row.get("due_date") or row.get("start")
            if not start:
                continue
            try:
                begins = _parse_date(start, zone)
                ends = _parse_date(row["end"], zone) if row.get("end") else None
            except (TypeError, ValueError):
                continue
            event = Event()
            event.add("uid", f"{kind}-{row['id']}@cegep-mcp.local")
            event.add("dtstamp", datetime(2026, 1, 1, tzinfo=timezone.utc))
            event.add("dtstart", begins)
            if ends is not None and type(ends) is type(begins) and ends > begins:
                event.add("dtend", ends)
            title = str(row.get("title", row.get("name", "Class event")))
            course_name = courses.get(row.get("course_id") or "")
            # The title carries the content ("Calculus: Test 2 + Slides 13-14"); the course leads.
            event.add("summary", f"{course_name}: {title}" if course_name else title)
            event.add("categories", row.get("category") or kind)
            description = (
                row.get("instructions") if kind == "evaluations" else row.get("description")
            )
            if kind == "outline_items":
                description = (
                    f'From the course document "{row.get("document_title")}" '
                    f"(heuristic): {row.get('source_line')}"
                )
            if description:
                event.add("description", description)
            calendar.add_component(event)
    return calendar.to_ical()
