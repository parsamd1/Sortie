"""Describe each file in a few compact lines: the only thing the AI ever sees.

Each file gets a number, so the AI can answer "file 12 goes to Taxes 2025"
without repeating long paths. Example:

    [12] untitled folder/old-scan.pdf | PDF, 2.3 MB | modified 2025-03-02 | pages: 3; title: Lease
         text: Residential lease agreement between ...
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .extract import Content, extract
from .scanner import Item


@dataclass(frozen=True)
class FileSummary:
    id: int
    item: Item
    content: Content

    def render(self) -> str:
        meta = [self.item.rel.as_posix()]
        kind = self.item.ext.lstrip(".").upper() or "no extension"
        if self.item.is_package:
            kind += " package"
        meta.append(f"{kind}, {human_size(self.item.size)}" if self.item.size is not None else kind)
        meta.append(f"modified {datetime.fromtimestamp(self.item.modified):%Y-%m-%d}")
        if self.content.details:
            meta.append("; ".join(f"{k}: {v}" for k, v in self.content.details.items()))
        lines = [f"[{self.id}] " + " | ".join(meta)]
        if self.content.text:
            lines.append("     text: " + self.content.text.replace("\n", " / "))
        elif self.content.note:
            lines.append(f"     ({self.content.note})")
        return "\n".join(lines)


def human_size(size: int | None) -> str:
    if size is None:
        return "?"
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} bytes"


def summarize(
    items: list[Item],
    read_contents: bool = True,
    max_chars: int = 1500,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[FileSummary]:
    """Number the items and read an excerpt of each (unless read_contents is False)."""
    summaries = []
    for index, item in enumerate(items, start=1):
        content = extract(item, max_chars=max_chars) if read_contents else Content()
        summaries.append(FileSummary(id=index, item=item, content=content))
        if on_progress:
            on_progress(index, len(items))
    return summaries
