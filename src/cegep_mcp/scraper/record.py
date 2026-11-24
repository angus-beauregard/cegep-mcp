"""Structural fixture scrubber: discard every original text/value before export."""

from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString


def scrub(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for element in soup.find_all(["script", "style", "meta", "iframe", "frame", "object", "embed"]):
        element.decompose()
    for node in list(soup.descendants):
        if isinstance(node, Comment):
            node.extract()
        elif isinstance(node, NavigableString) and node.strip():
            node.replace_with("Synthetic text")
    for tag in soup.find_all(True):
        # Retain structural classes only; ids may contain account/message identifiers.
        attrs: dict = {}
        for key in ("class", "type", "colspan", "rowspan"):
            if key in tag.attrs:
                attrs[key] = tag.attrs[key]
        if tag.name == "a" and tag.get("href"):
            path = urlsplit(str(tag["href"])).path
            attrs["href"] = "/synthetic" if not path.startswith("/") else "/synthetic"
        tag.attrs = attrs
    return str(soup)
