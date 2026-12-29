"""Read a short excerpt of what a file contains, for the AI to group files by meaning.

Only the beginning of each file is read (a few thousand characters at most).
Nothing here sends anything anywhere: this module only reads local files.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .scanner import Item

DEFAULT_MAX_CHARS = 1500


@dataclass
class Content:
    """What could be learned about a file's contents."""

    text: str = ""                                       # excerpt of the text, whitespace tidied
    details: dict[str, str] = field(default_factory=dict)  # e.g. pages, title, date taken
    note: str | None = None                              # why the contents weren't read, if they weren't


Reader = Callable[[Path, int], Content]

TEXT_EXTENSIONS = {
    "txt", "md", "markdown", "csv", "tsv", "log", "json", "yaml", "yml", "xml",
    "html", "htm", "css", "scss", "ini", "cfg", "conf", "toml", "tex", "srt", "vtt",
    "py", "js", "ts", "jsx", "tsx", "java", "c", "cpp", "h", "hpp", "cs", "go",
    "rs", "rb", "php", "swift", "kt", "sh", "sql", "r", "lua", "ics", "vcf",
}


def tidy(text: str, max_chars: int) -> str:
    """Collapse runs of whitespace and cut to max_chars."""
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + " …"
    return text


def read_text_file(path: Path, max_chars: int) -> Content:
    # Read a little more than needed: whitespace collapses, multibyte chars take room.
    with path.open("rb") as fh:
        raw = fh.read(max_chars * 4)
    if b"\x00" in raw:
        return Content(note="looks like binary data, not text")
    return Content(text=tidy(raw.decode("utf-8", errors="replace"), max_chars))


class MissingLibrary(Exception):
    """An optional package needed to read this file type isn't installed."""


def read_pdf(path: Path, max_chars: int) -> Content:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise MissingLibrary("pypdf")
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # damaged PDFs are reported our way
    reader = PdfReader(path)
    if reader.is_encrypted:
        return Content(details={"pages": str(len(reader.pages))}, note="password-protected PDF")
    details = {"pages": str(len(reader.pages))}
    meta = reader.metadata or {}
    for key, label in (("/Title", "title"), ("/Author", "author"), ("/Subject", "subject")):
        value = str(meta.get(key) or "").strip()
        if value:
            details[label] = value[:200]
    parts: list[str] = []
    collected = 0
    for page in reader.pages[:10]:  # the first pages say what a document is about
        page_text = page.extract_text() or ""
        parts.append(page_text)
        collected += len(page_text)
        if collected >= max_chars * 2:
            break
    text = tidy("\n".join(parts), max_chars)
    return Content(text=text, details=details,
                   note=None if text else "no text found (possibly a scanned image)")


def read_docx(path: Path, max_chars: int) -> Content:
    try:
        import docx
    except ImportError:
        raise MissingLibrary("python-docx")
    document = docx.Document(str(path))
    details = {}
    props = document.core_properties
    for label, value in (("title", props.title), ("author", props.author), ("subject", props.subject)):
        if value and value.strip():
            details[label] = value.strip()[:200]
    parts: list[str] = []
    collected = 0
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text)
            collected += len(paragraph.text)
            if collected >= max_chars * 2:
                break
    if collected < max_chars:  # forms and invoices often keep their text in tables
        for table in document.tables[:5]:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    text = tidy("\n".join(parts), max_chars)
    return Content(text=text, details=details, note=None if text else "empty document")


EXIF_MAKE, EXIF_MODEL, EXIF_DATETIME = 271, 272, 306
EXIF_IFD, EXIF_DATETIME_ORIGINAL = 0x8769, 36867
HEIF_EXTENSIONS = {"heic", "heif"}  # iPhone photos; Pillow needs the pillow-heif plugin
PHOTO_EXTENSIONS = {"jpg", "jpeg", "png", "tif", "tiff", "webp"} | HEIF_EXTENSIONS

_heif_ready = False


def _enable_heif() -> None:
    global _heif_ready
    if not _heif_ready:
        try:
            import pillow_heif
        except ImportError:
            raise MissingLibrary("pillow-heif")
        pillow_heif.register_heif_opener()
        _heif_ready = True


def read_photo(path: Path, max_chars: int) -> Content:
    """Photo metadata only: size, date taken, camera. GPS location is deliberately NOT read."""
    try:
        from PIL import Image
    except ImportError:
        raise MissingLibrary("Pillow")
    if path.suffix.lower().lstrip(".") in HEIF_EXTENSIONS:
        _enable_heif()
    with Image.open(path) as image:
        details = {"dimensions": f"{image.width}x{image.height}"}
        exif = image.getexif()
        taken = exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL) or exif.get(EXIF_DATETIME)
        if taken:
            details["date taken"] = str(taken).strip()
        camera = " ".join(str(exif.get(tag, "")).strip() for tag in (EXIF_MAKE, EXIF_MODEL)).strip()
        if camera:
            details["camera"] = camera[:100]
    return Content(details=details)


READERS: dict[str, Reader] = {ext: read_text_file for ext in TEXT_EXTENSIONS}
READERS["pdf"] = read_pdf
READERS["docx"] = read_docx
READERS.update({ext: read_photo for ext in PHOTO_EXTENSIONS})


MAX_FILE_BYTES = 100 * 1024 * 1024  # bigger files are judged by name and type only


def extract(item: Item, max_chars: int = DEFAULT_MAX_CHARS, max_bytes: int = MAX_FILE_BYTES) -> Content:
    """Read what we can about an item's contents. Never raises for a bad file."""
    if item.is_cloud_placeholder:
        return Content(note="stored in iCloud only; not read, since that would download it")
    if item.is_package:
        return Content(note="app or package; contents not read")
    if item.size is not None and item.size > max_bytes:
        return Content(note=f"larger than {max_bytes // (1024 * 1024)} MB; contents not read")
    reader = READERS.get(item.ext.lstrip("."))
    if reader is None:
        return Content(note="contents of this file type aren't read")
    try:
        return reader(item.path, max_chars)
    except MissingLibrary as exc:
        return Content(note=f"needs the optional '{exc}' package: pip install -e \".[ai]\"")
    except Exception as exc:  # a damaged file must not stop the whole run
        return Content(note=f"could not be read ({type(exc).__name__})")
