"""Human-browsable copy of everything: library/<course>/<category>/<date> <title>.<ext>.

Files are hard links to the content-addressed originals (no extra disk). Links and videos
become clickable .webloc (macOS) and .url files. Replaced or removed items are moved into
_superseded/ or _removed/ inside their folder, never deleted."""

import os
import re
import shutil
from pathlib import Path
from xml.sax.saxutils import escape

from dateutil.parser import parse

from cegep_mcp.adapters.local.storage import LocalBlobs


def safe(name: str, limit: int = 80) -> str:
    cleaned = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", " ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return (cleaned or "untitled")[:limit].strip(" .")


def stamp(posted_at: str | None) -> str:
    try:
        return parse((posted_at or "").replace("\xa0", " ")).date().isoformat()
    except (ValueError, OverflowError):
        return "undated"


def folder_for(record: dict) -> str:
    course = record.get("course_code") or record.get("course_name") or record["course_id"][:8]
    category = record.get("category") or "Uncategorized"
    if record.get("course_plan"):
        category = "Course plan"
    return f"library/{safe(course)}/{safe(category)}"


def target_name(record: dict, suffix: str) -> str:
    title = safe(record["title"])
    if suffix and title.lower().endswith(suffix.lower()):
        title = title[: -len(suffix)]  # titles that already carry their extension
    return f"{stamp(record.get('posted_at'))} {title}{suffix}"


def _webloc(url: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>URL</key>'
        f"<string>{escape(url)}</string></dict></plist>\n"
    ).encode()


def _put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data)
    path.chmod(0o600)


def _archive(blobs: LocalBlobs, folder: str, name: str, tag: str) -> None:
    """Move an existing library entry out of the way into _superseded/ or _removed/."""
    existing = blobs.path(f"{folder}/{name}")
    if not existing.exists():
        return
    stem, dot, ext = name.rpartition(".")
    digest = existing.stat().st_ino
    destination = blobs.path(f"{folder}/{tag}/{stem or name} ({digest}){dot}{ext}")
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.move(existing, destination)


def place(blobs: LocalBlobs, record: dict) -> None:
    folder = folder_for(record)
    if record.get("kind") == "file" and record.get("blob_path"):
        suffix = Path(record["blob_path"]).suffix
        name = target_name(record, suffix)
        source = blobs.path(record["blob_path"])
        destination = blobs.path(f"{folder}/{name}")
        if destination.exists() and destination.stat().st_ino == source.stat().st_ino:
            return
        _archive(blobs, folder, name, "_superseded")
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.link(source, destination)
        except OSError:
            shutil.copy2(source, destination)
    elif record.get("external_url"):
        url = record["external_url"]
        base = target_name(record, "")
        _put(blobs.path(f"{folder}/{base}.webloc"), _webloc(url))
        _put(blobs.path(f"{folder}/{base}.url"), f"[InternetShortcut]\r\nURL={url}\r\n".encode())


def retire(blobs: LocalBlobs, record: dict) -> None:
    """A removed item leaves the live folder but stays on disk."""
    folder = folder_for(record)
    suffixes = (
        [Path(record["blob_path"]).suffix] if record.get("blob_path") else [".webloc", ".url"]
    )
    for suffix in suffixes:
        _archive(blobs, folder, target_name(record, suffix), "_removed")


def rebuild(blobs: LocalBlobs, active: list[dict], removed: list[dict]) -> int:
    """Regenerate the whole derived library from the index (originals are never touched)."""
    root = blobs.path("library")
    if root.exists():
        shutil.rmtree(root)
    for record in active:
        place(blobs, record)
    for record in removed:
        place(blobs, record)
        retire(blobs, record)
    return sum(1 for p in root.rglob("*") if p.is_file()) if root.exists() else 0
