"""Pure HTML parsers. Session-bearing links are returned separately from records."""

import hashlib
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup


class LayoutChanged(ValueError):
    pass


def stable(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:24]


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


def grades(html: str, selectors: dict, course: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(selectors["table"])
    if not table:
        raise LayoutChanged("grades: table missing")
    records, category = [], ""
    for row in table.select("tr"):
        if "tr-header-cat" in str(row.get("class", "")):
            category = row.get_text(" ", strip=True).split("Weight of this category:")[0].strip()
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
            }
        )
    return records


def evaluations(html: str, selectors: dict, course: str) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(selectors["table"])
    if not table:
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


def documents(html: str, selectors: dict, course: str, base: str) -> tuple[list[dict], dict]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    targets: dict = {}
    for row in soup.select("tr.itemDataGrid"):
        link = row.select_one(selectors["document_titles"])
        if not link:
            continue
        raw = str(link.get("href", ""))
        candidate = raw
        if raw.startswith("javascript:"):
            match = re.search(r"CallPageVisualiseDocument\('([^']+)'", raw)
            if not match:
                continue
            candidate = match[1]
        if not urlsplit(urljoin(base, candidate)).path.lower().endswith("/visualisedocument.aspx"):
            continue
        url = urljoin(base, candidate)
        query = parse_qs(urlsplit(url).query)
        identity = query.get(
            "IDDocCoursDocument", [row.get("id") or stable(course, link.get_text())]
        )[0]
        title = link.get_text(" ", strip=True)
        category_tag = row.find_parent("tbody")
        category = str(category_tag.get("id") or "").strip() if category_tag else ""
        category = category if re.fullmatch(r"[A-Z_ -]{2,50}", category) else ""
        date_tag = row.select_one(".date-doc")
        posted = date_tag.get_text(" ", strip=True) if date_tag else None
        records.append(
            {
                "id": identity,
                "course_id": course,
                "title": title,
                "category": category,
                "posted_at": posted,
            }
        )
        targets[identity] = url
    return records, targets
