"""Pure HTML parsers. Session-bearing links are returned separately from records."""

import hashlib
import re
from html import unescape as html_unescape
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup


class LayoutChanged(ValueError):
    pass


def stable(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:24]


def teacher_from(description: str) -> str | None:
    """Teacher is the trailing element of the card description (after an em dash or comma)."""
    tail = description.rsplit("\u2014", 1)[-1] if "\u2014" in description else description
    last = tail.rsplit(",", 1)[-1].strip()
    return last if last and not re.search(r"\d", last) and " " in last else None


def video_target(html: str) -> str | None:
    """Destination of a portal video page: its embedded player, as a normal watch link."""
    frame = BeautifulSoup(html, "html.parser").select_one("iframe[src]")
    if not frame:
        return None
    src = str(frame["src"])
    if src.startswith("//"):
        src = "https:" + src
    match = re.match(r"https?://(?:www\.)?youtube(?:-nocookie)?\.com/embed/([\w-]+)", src)
    return f"https://www.youtube.com/watch?v={match[1]}" if match else src


def courses(html: str, selectors: dict, base: str) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select(selectors["cards"])
    if not cards:
        raise LayoutChanged("courses: cards missing")
    records: list[dict] = []
    targets: dict = {}
    for card in cards:
        title = card.select_one(selectors["title"])
        desc = card.select_one(selectors["description"])
        if not title or not desc:
            raise LayoutChanged("courses: title or description missing")
        name, description = title.get_text(" ", strip=True), desc.get_text(" ", strip=True)
        code = re.search(r"\b\d{3}-[A-Z0-9]{3}-[A-Z0-9]{2}\b", name + " " + description)
        identity = stable(name, description)
        records.append(
            {
                "id": identity,
                "name": name,
                "code": code.group() if code else None,
                "description": description,
                "teacher": teacher_from(description),
                "semester": "current",
            }
        )
        targets[identity] = {}
        for link in card.select(selectors["links"]):
            text = link.get_text(" ", strip=True)
            for label, kind in [
                ("Documents and videos", "documents"),
                ("Assignments", "evaluations"),
                ("Evaluation grades", "grades"),
                ("Events", "calendar_events"),
            ]:
                if text.startswith(label) or (kind == "calendar_events" and "Events" in text):
                    targets[identity][kind] = urljoin(base, str(link["href"]))
    return records, targets


def _number(text: str) -> int | float:
    return float(text) if "." in text else int(text)


def portal_counts(html: str, selectors: dict, counts: dict) -> dict[str, dict]:
    """Per-course totals the portal itself prints on the landing cards (the checksum).

    A pattern that does not match yields None: unverifiable, never zero."""
    soup = BeautifulSoup(html, "html.parser")
    result: dict[str, dict] = {}
    for card in soup.select(selectors["cards"]):
        title = card.select_one(selectors["title"])
        desc = card.select_one(selectors["description"])
        if not title or not desc:
            raise LayoutChanged("courses: title or description missing")
        text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        found = {}
        for name, pattern in counts.items():
            match = re.search(pattern, text)
            found[name] = _number(match[1]) if match else None
        result[stable(title.get_text(" ", strip=True), desc.get_text(" ", strip=True))] = found
    return result


def grades(html: str, selectors: dict, course: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(selectors["table"])
    if not table:
        raise LayoutChanged("grades: table missing")
    records, category, drops = [], "", False
    for row in table.select("tr"):
        if "tr-header-cat" in str(row.get("class", "")):
            header = row.get_text(" ", strip=True)
            category = header.split("Weight of this category:")[0].strip()
            drops = selectors.get("drop_note", "\0") in header
            continue
        cells = row.find_all("td", recursive=False)
        if len(cells) != 6 or not cells[1].get_text(strip=True).rstrip(".").isdigit():
            continue
        title = cells[2].get_text(" ", strip=True)
        mark = cells[3].get_text(" ", strip=True)
        average = cells[4].get_text(" ", strip=True)
        weight = cells[5].get_text(" ", strip=True)

        def ratio(text):
            match = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", text)
            return [float(match[1]), float(match[2])] if match else [None, None]

        score, maximum = ratio(mark)
        class_score, class_maximum = ratio(average)
        w = re.search(r"(\d+(?:\.\d+)?)%", weight)
        records.append(
            {
                "id": stable(course, category, title),
                "course_id": course,
                "title": title,
                "category": category,
                "score": score,
                "maximum": maximum,
                "weight": float(w[1]) if w else None,
                "class_average": class_score,
                "class_maximum": class_maximum,
                "standard_deviation": None,
                "posted_at": None,
                "running_average": None,
                "category_drops_lowest": drops,
            }
        )
    return records


def evaluations(html: str, selectors: dict, course: str) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(selectors["table"])
    if not table:
        empty = selectors.get("empty_text")
        if empty and empty in soup.get_text(" ", strip=True):
            return [], {}
        raise LayoutChanged("evaluations: table missing")
    records: list[dict] = []
    targets: dict = {}
    for row in table.select("tr")[1:]:
        cells = row.find_all("td", recursive=False)
        if len(cells) < 4:
            continue
        title = cells[1].get_text(" ", strip=True)
        identity = stable(course, title)
        raw_date = cells[2].get_text(" ", strip=True)
        from dateutil.parser import parse

        try:
            due = parse(raw_date, fuzzy=True).isoformat()
        except (ValueError, OverflowError):
            due = None
        records.append(
            {
                "id": identity,
                "course_id": course,
                "title": title,
                "due_date": due,
                "due_date_text": raw_date,
                "status": cells[3].get_text(" ", strip=True),
                "weight": None,
                "instructions": None,
            }
        )
        link = cells[1].find("a")
        match = re.search(r"OpenCentre\('([^']+)'", str(link.get("onclick", ""))) if link else None
        if match:
            targets[identity] = match[1]
    return records, targets


def _js_args(href: str) -> dict[str, list[str]]:
    """Quoted string arguments of each javascript: call in an anchor href."""
    calls: dict[str, list[str]] = {}
    for name, args in re.findall(r"(\w+)\(([^()]*)\)", html_unescape(href)):
        calls[name] = re.findall(r"'([^']*)'", args)
    return calls


def documents(html: str, selectors: dict, course: str, base: str) -> tuple[list[dict], dict]:
    """Every listed item: files (downloadable), external links, videos, and unknown kinds.

    Rows alternate between two CSS classes, so the title anchors are the unit of count; the
    Léa landing page reports the same total, which the scraper reconciles against."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    targets: dict = {}
    for link in soup.select(selectors["document_titles"]):
        raw = str(link.get("href", ""))
        calls = _js_args(raw) if raw.startswith("javascript:") else {}
        page_arg = (calls.get("CallPageVisualiseDocument") or calls.get("VisualiserVideo") or [""])[
            0
        ]
        external = (calls.get("ValiderLienDocExterne") or [""])[0]
        candidate = page_arg if calls else raw
        url = urljoin(base, candidate)
        path = urlsplit(url).path.lower()
        if external:
            kind = "link"
        elif path.endswith("/visualisedocument.aspx"):
            kind = "file"
        elif path.endswith("/visualisevideo.aspx"):
            kind = "video"
        else:
            kind = "unknown"
        query = parse_qs(urlsplit(url).query)
        row = link.find_parent("tr")
        title = link.get_text(" ", strip=True)
        identity = query.get("IDDocCoursDocument", [None])[0] or (
            str(row.get("id")) if row and row.get("id") else stable(course, title, raw[:80])
        )
        group = link.find_parent("tbody", id=True)
        category = str(group.get("id")).strip() if group else ""
        date_tag = row.select_one(".date-doc") if row else None
        date_span = date_tag.select_one("span") if date_tag else None
        posted = (date_span or date_tag).get_text(" ", strip=True) if date_tag else None
        description = row.select_one(".lblTitreDocumentDansListe-Description") if row else None
        label = row.select_one(".colVoirTelecharger img[title]") if row else None
        listed = str(label.get("title")) if label else None
        size = re.search(r"\(([\d.,]+\s*[KMG]?B)\)\s*$", listed or "")
        record = {
            "id": identity,
            "course_id": course,
            "title": title,
            "category": category,
            "posted_at": posted,
            "kind": kind,
            "description": description.get_text(" ", strip=True) if description else None,
            "unseen": bool(row and row.select_one(".classeEtoileNouvDoc")),
            "listed_file": re.sub(r"\s*\([^()]*\)\s*$", "", listed) if listed else None,
            "listed_size": size[1] if size else None,
        }
        if category == "[PLAN_COURS]":
            record["course_plan"] = True
        if external:
            record["external_url"] = unquote(external)
        records.append(record)
        if kind in ("file", "video"):
            targets[identity] = url
        if kind in ("video", "unknown"):
            record["portal_path"] = urlsplit(url).path
    return records, targets
