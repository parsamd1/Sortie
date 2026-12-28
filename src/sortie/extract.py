"""Read a short excerpt of what a file contains, for the AI to group files by meaning.

Only the beginning of each file is read (a few thousand characters at most).
Nothing here sends anything anywhere: this module only reads local files.
"""

from __future__ import annotations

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


READERS: dict[str, Reader] = {ext: read_text_file for ext in TEXT_EXTENSIONS}


def extract(item: Item, max_chars: int = DEFAULT_MAX_CHARS) -> Content:
    """Read what we can about an item's contents. Never raises for a bad file."""
    reader = READERS.get(item.ext.lstrip("."))
    if reader is None:
        return Content(note="contents of this file type aren't read")
    try:
        return reader(item.path, max_chars)
    except Exception as exc:  # a damaged file must not stop the whole run
        return Content(note=f"could not be read ({type(exc).__name__})")
