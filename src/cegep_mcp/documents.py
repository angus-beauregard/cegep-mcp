"""Local document conversion, FTS indexing, and lazy PDF rendering."""

import csv
import hashlib
import io
import json
import logging
import re
import shutil
import subprocess
from pathlib import Path

import pypdfium2 as pdfium
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from cegep_mcp.adapters.local.storage import LocalBlobs, SQLiteIndex
from cegep_mcp.core.budget import text_chunks

logging.getLogger("pypdf").disabled = True


def rtf_text(source: str) -> str:
    """Plain text from RTF: drops destinations and control words, keeps escaped characters."""
    source = re.sub(r"\{\\\*[^{}]*\}", "", source)
    source = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m[1]).decode("cp1252"), source)
    source = re.sub(r"\\(par|line|row)\b ?", "\n", source)
    source = re.sub(r"\\tab\b ?", "\t", source)
    source = re.sub(r"\\[a-zA-Z]+-?\d* ?|\\[^a-zA-Z]|[{}]", "", source)
    return re.sub(r"\n{3,}", "\n\n", source).strip()


class Documents:
    def __init__(self, blobs: LocalBlobs, index: SQLiteIndex):
        self.blobs, self.index = blobs, index

    def ingest(self, identity: str, filename: str, data: bytes, metadata: dict) -> dict:
        if len(data) > 100 * 1024 * 1024:
            raise ValueError("Document exceeds the 100 MB download limit")
        digest = hashlib.sha256(data).hexdigest()
        suffix = Path(filename).suffix.lower()
        original = self.blobs.put(f"originals/{digest}{suffix}", data)
        pages = []
        state = "converted"
        if suffix == ".pdf":
            reader = PdfReader(io.BytesIO(data))
            pages = [page.extract_text() or "" for page in reader.pages]
        elif suffix == ".docx":
            doc = Document(io.BytesIO(data))
            pages = [
                "\n\n".join(
                    ("# " if p.style and p.style.name.startswith("Heading") else "") + p.text
                    for p in doc.paragraphs
                )
                + "\n"
                + "\n".join(
                    " | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows
                )
            ]
        elif suffix == ".pptx":
            slides = Presentation(io.BytesIO(data)).slides
            for slide in slides:
                text = "\n".join(shape.text for shape in slide.shapes if shape.has_text_frame)
                for shape in slide.shapes:
                    for prop in shape._element.xpath(".//p:cNvPr"):
                        if prop.get("descr"):
                            text += "\nAlt text: " + prop.get("descr")
                if slide.has_notes_slide:
                    text += "\nSpeaker notes:\n" + slide.notes_slide.notes_text_frame.text
                pages.append(text)
        elif suffix == ".xlsx":
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            pages = [
                "# "
                + sheet.title
                + "\n"
                + "\n".join(
                    " | ".join("" if x is None else str(x) for x in row)
                    for row in sheet.iter_rows(values_only=True)
                )
                for sheet in wb
            ]
            wb.close()
        elif suffix == ".csv":
            pages = [
                "\n".join(
                    " | ".join(row) for row in csv.reader(io.StringIO(data.decode("utf-8-sig")))
                )
            ]
        elif suffix == ".rtf":
            pages = [rtf_text(data.decode("latin-1"))]
        elif suffix in (".txt", ".md"):
            pages = [data.decode("utf-8-sig", errors="replace")]
        elif suffix in (".png", ".jpg", ".jpeg", ".tiff"):
            pages = [""]
        else:
            state = "unsupported"
        visual = [n for n, text in enumerate(pages, 1) if len(text.strip()) < 80]
        markdown = "\n\n".join(
            f"## Page {n}\n\n{text}"
            + (f"\n[page {n}: image-heavy, call get_page_image]" if n in visual else "")
            for n, text in enumerate(pages, 1)
        )
        frontmatter = {
            key: metadata.get(key)
            for key in (
                "course_code",
                "course_name",
                "teacher",
                "category",
                "posted_at",
                "due_date",
                "source_page",
            )
        }
        frontmatter.update(original_filename=Path(filename).name, sha256=digest)
        # JSON is valid YAML and safely quotes metadata with newlines.
        md_path = self.blobs.put(
            f"markdown/{digest}.md",
            ("---\n" + json.dumps(frontmatter, ensure_ascii=False) + "\n---\n" + markdown).encode(),
        )
        record = dict(
            metadata,
            original_name=Path(filename).name,
            sha256=digest,
            blob_path=original,
            md_path=md_path,
            size=len(data),
            pages=len(pages),
            visual_pages=visual,
            converted_state=state,
            id=identity,
        )
        self.index.upsert("documents", identity, record)
        with self.index.db:
            self.index.db.execute("DELETE FROM document_chunks WHERE doc_id=?", (identity,))
            for page, text in enumerate(pages, 1):
                if page in visual:
                    text += f"\n[page {page}: image-heavy, call get_page_image]"
                for chunk in text_chunks(text, 1800):
                    self.index.db.execute(
                        "INSERT INTO document_chunks VALUES(?,?,?,?,?,?)",
                        (
                            identity,
                            metadata.get("course_id"),
                            metadata.get("category"),
                            page,
                            f"Page {page}",
                            chunk["text"],
                        ),
                    )
        return record

    def reprocess(self, identity: str) -> dict:
        """Convert a stored original again with the current converters (nothing re-downloaded)."""
        record = self.index.get("documents", identity)
        data = self.blobs.get(record["blob_path"])
        return self.ingest(identity, record["original_name"], data, record)

    def read(
        self, identity: str, pages: str | None = None, section: str | None = None
    ) -> list[dict]:
        doc = self.index.get("documents", identity)
        rows = self.index.db.execute(
            "SELECT page,heading,text FROM document_chunks WHERE doc_id=? ORDER BY rowid",
            (identity,),
        ).fetchall()
        selected: set[int] | None = None
        if pages:
            selected = set()
            for part in pages.split(","):
                bounds = [int(x) for x in part.split("-")]
                if len(bounds) > 2 or min(bounds) < 1 or max(bounds) > 100000:
                    raise ValueError("Invalid page range")
                selected.update(range(bounds[0], bounds[-1] + 1))
        if doc["converted_state"] == "unsupported":
            return [{"text": "Unsupported document type; use get_original_link.", "page": 0}]
        result = [
            dict(chunk, page=row["page"], heading=row["heading"])
            for row in rows
            if (selected is None or int(row["page"]) in selected)
            and (not section or section.casefold() in row["heading"].casefold())
            for chunk in text_chunks(row["text"])
        ]

        # OCR only the explicitly requested visual pages, cached on disk.
        if selected:
            for page in sorted(selected.intersection(doc["visual_pages"])):
                text = self.ocr(identity, page)
                result.extend(
                    dict(chunk, page=page, heading=f"Page {page} OCR")
                    for chunk in text_chunks(text)
                )
        return result

    def ocr(self, identity: str, page: int) -> str:
        doc = self.index.get("documents", identity)
        cache = f"ocr/{doc['sha256']}/{page}.txt"
        path = self.blobs.path(cache)
        if path.exists():
            return path.read_text()
        executable = shutil.which("tesseract")
        if not executable:
            return "[OCR unavailable: install Tesseract or call get_page_image]"
        try:
            result = subprocess.run(
                [executable, str(self.page_image(identity, page)), "stdout"],
                capture_output=True,
                timeout=60,
                check=True,
            )
        except (subprocess.SubprocessError, ValueError):
            return "[OCR unavailable for this page; call get_page_image]"
        text = result.stdout.decode("utf-8", errors="replace")
        self.blobs.put(cache, text.encode())
        return text

    def page_image(self, identity: str, page: int) -> Path:
        doc = self.index.get("documents", identity)
        if page < 1 or page > doc["pages"]:
            raise ValueError("Page out of range")
        if Path(doc["blob_path"]).suffix in (".png", ".jpg", ".jpeg", ".tiff"):
            return self.blobs.path(doc["blob_path"])
        if not doc["blob_path"].endswith(".pdf"):
            raise ValueError(
                "Image rendering is available for PDF; PPTX rendering requires the optional LibreOffice adapter"
            )
        key = f"rendered/{doc['sha256']}/{page}.png"
        path = self.blobs.path(key)
        if not path.exists():
            pdf = pdfium.PdfDocument(self.blobs.get(doc["blob_path"]))
            image = pdf[page - 1].render(scale=1.5).to_pil()
            output = io.BytesIO()
            image.save(output, format="PNG")
            self.blobs.put(key, output.getvalue())
            pdf.close()
        return path
