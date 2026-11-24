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


WEEKDAYS = {
    "mon": 0, "lun": 0, "tue": 1, "mar": 1, "wed": 2, "mer": 2, "thu": 3, "jeu": 3,
    "fri": 4, "ven": 4, "sat": 5, "sam": 5, "sun": 6, "dim": 6,
}  # fmt: skip


def schedule_from(description: str, course: str, name: str) -> list[dict]:
    """Recurring weekly meetings printed on the card, e.g. 'Mon 13:30, Wed 13:30'."""
    items = []
    for day, clock in re.findall(r"\b([A-Za-zéû]{3})[a-zéû.]*\s+(\d{1,2}:\d{2})", description):
        weekday = WEEKDAYS.get(day.lower())
        if weekday is None:
            continue
        start = clock.zfill(5)
        items.append(
            {
                "id": stable(course, str(weekday), start),
                "course_id": course,
                "title": name,
                "weekday": weekday,
                "start_time": start,
                "recurring": "weekly",
            }
        )
    return items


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


def news_cards(html: str, selectors: dict, base: str) -> tuple[list[dict], dict]:
    """Latest-news cards (home page or the 'display all' list) and their detail URLs."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []
    targets: dict = {}
    for card in soup.select(selectors["cards"]):
        href = html_unescape(str(card.get("href", "")))
        news_id = next(iter(parse_qs(urlsplit(href).query).get("idNews", [])), None)
        title = str(card.get("title") or card.get_text(" ", strip=True))
        if not news_id:
            news_id = stable(title)
        records.append({"id": news_id, "title": title.strip()})
        targets[news_id] = urljoin(base, href)
    return records, targets


def news_detail(html: str, selectors: dict) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one(selectors["detail_title"])
    body = soup.select_one(selectors["detail_body"])
    if not title or not body:
        raise LayoutChanged("news: title or body missing")
    return {
        "title": title.get_text(" ", strip=True),
        "body": body.get_text("\n", strip=True),
        "links": sorted(
            {str(a["href"]) for a in body.select("a[href]") if str(a["href"]).startswith("http")}
        ),
    }


def whats_new(html: str, selectors: dict) -> list[dict]:
    """The What's-new panel: one card per service, with the portal's own count in its text."""
    soup = BeautifulSoup(html, "html.parser")
    records = []
    for card in soup.select(selectors["cards"]):
        text_tag = card.select_one(selectors["text"])
        text = re.sub(r"\s+", " ", (text_tag or card).get_text(" ", strip=True))
        number = re.search(r"\d+", text)
        service = str(card.get("data-type-service") or stable(text))
        records.append(
            {
                "id": service,
                "service": service,
                "text": text,
                "count": int(number[0]) if number else None,
                "action": str(card.get("title") or ""),
            }
        )
    return records


def calendar_month(html: str, selectors: dict, course: str) -> dict:
    """One month of a class calendar: events (from tooltips) and the prev/next month links."""
    soup = BeautifulSoup(html, "html.parser")
    month_tag = soup.select_one(selectors["month"])
    if not month_tag:
        raise LayoutChanged("events: month header missing")
    from dateutil.parser import parse

    month = parse(month_tag.get_text(" ", strip=True)).strftime("%Y-%m")
    events = []
    for cell in soup.select(selectors["cell"]):
        links = cell.select(selectors["link"])
        for n, tip in enumerate(cell.select(selectors["tooltip"])):
            lines = [x.strip() for x in tip.get_text("\n").split("\n") if x.strip()]
            bold = tip.select_one("span")
            kind = bold.get_text(" ", strip=True) if bold else None
            klass = next((x for x in lines if x.startswith(selectors["class_prefix"])), None)
            weight = re.search(selectors["weight"], " ".join(lines))
            when = next((m[1] for x in lines if (m := re.match(selectors["date"], x))), None)
            rest = [
                x
                for x in lines
                if x != klass
                and x != kind
                and not re.match(selectors["date"], x)
                and not re.search(selectors["weight"], x)
            ]
            href = str(links[n]["href"]) if n < len(links) else ""
            eval_id = re.search(selectors["eval_id"], html_unescape(href))
            try:
                day = parse(when).date().isoformat() if when else None
            except (ValueError, OverflowError):
                day = None
            title = rest[0] if rest else ""
            if day and day[:7] != month:
                continue  # spill-over day from a neighbouring month: that month's page owns it
            events.append(
                {
                    "id": f"{course}:{eval_id[1]}"
                    if eval_id
                    else stable(course, kind or "", title, when or ""),
                    "course_id": course,
                    "month": month,
                    "type": kind,
                    "title": title,
                    "class_label": klass,
                    "weight": float(weight[1]) if weight else None,
                    "date": day,
                    "date_text": when,
                    "evaluation_ref": eval_id[1] if eval_id else None,
                }
            )

    def nav(key: str) -> str | None:
        link = soup.select_one(selectors[key])
        return html_unescape(str(link["href"])) if link and link.get("href") else None

    return {"month": month, "events": events, "prev": nav("prev"), "next": nav("next")}


def mio_rows(html: str, selectors: dict) -> list[dict]:
    """Messages listed in one page of a MIO folder, keyed by the portal's message id."""
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.select(selectors["rows"])
    if not soup.select_one("#lstMIO"):
        raise LayoutChanged("mio: list table missing")
    result = []
    for row in rows:
        marker = row.select_one(selectors["message_id"])
        if not marker or not marker.get("data-message"):
            raise LayoutChanged("mio: message id missing")
        title = row.select_one(selectors["subject"])
        subject_tag = title.select_one("em") if title else None
        subject = (subject_tag or title).get_text(" ", strip=True) if title else ""
        date_tag = row.select_one(selectors["date"])
        date_text = date_tag.get_text(" ", strip=True) if date_tag else ""
        day = re.search(r"\d{4}-\d{2}-\d{2}", date_text)
        sender = row.select_one(selectors["sender"])
        size = row.select_one(selectors["size"])
        result.append(
            {
                "id": str(marker["data-message"]),
                "subject": subject,
                "sender": sender.get_text(" ", strip=True) if sender else "",
                "date_text": date_text,
                "date": day[0] if day else None,
                "unread": "newmsg" in str(row.get("class", "")),
                "has_attachment": selectors["attachment_marker"] in str(row),
                "size_text": re.sub(r"\s+", " ", size.get_text(" ", strip=True)) if size else None,
                "sent_by_me": row.get("data-ismioenvoi") == "1",
            }
        )
    return result


def mio_detail(html: str, selectors: dict, base: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(selectors["body"])
    if not body:
        raise LayoutChanged("mio: message body missing")
    attachments = []
    for link in soup.select(selectors["attachments"]):
        href = html_unescape(str(link.get("href", "")))
        query = parse_qs(urlsplit(href).query)
        if "IdAttachement" not in query:
            continue
        attachments.append(
            {
                "id": query["IdAttachement"][0],
                "name": link.get_text(" ", strip=True),
                "url": urljoin(base, href),
            }
        )
    to = soup.select_one(selectors["recipients"])
    return {
        "body": body.get_text("\n", strip=True),
        "recipients": to.get_text(" ", strip=True) if to else None,
        "attachments": attachments,
    }
