"""Rule-based grouping (v0.1): decide a folder for each file from its name and type.

This is the "no AI" baseline. In v0.2 the AI handles what these rules can't.
"""

from __future__ import annotations

import re

from .scanner import Item

# Checked first: filename patterns that beat the file type.
NAME_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^(screenshot|screen shot|cleanshot)\b", re.I), "Screenshots"),
    (re.compile(r"^screen recording\b", re.I), "Screen Recordings"),
]

EXTENSION_RULES: dict[str, set[str]] = {
    "Images": {
        "jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic", "heif",
        "svg", "ico", "raw", "cr2", "cr3", "nef", "arw", "dng", "orf", "rw2",
    },
    "Videos": {"mp4", "mov", "avi", "mkv", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "3gp"},
    "Audio": {"mp3", "wav", "aac", "flac", "m4a", "ogg", "wma", "aif", "aiff", "opus", "mid", "midi"},
    "Documents": {"pdf", "doc", "docx", "odt", "rtf", "rtfd", "txt", "md", "pages", "tex"},
    "Spreadsheets": {"xls", "xlsx", "xlsm", "csv", "tsv", "ods", "numbers"},
    "Presentations": {"ppt", "pptx", "key", "odp"},
    "Archives": {"zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz"},
    "Apps & Installers": {"dmg", "pkg", "mpkg", "app", "exe", "msi", "iso"},
    "Code": {
        "py", "js", "ts", "jsx", "tsx", "html", "htm", "css", "scss", "java", "c",
        "cpp", "h", "hpp", "cs", "go", "rs", "rb", "php", "swift", "kt", "sh",
        "json", "yaml", "yml", "xml", "sql", "ipynb", "r", "lua",
    },
    "Fonts": {"ttf", "otf", "woff", "woff2"},
    "eBooks": {"epub", "mobi", "azw", "azw3"},
    "Design": {"psd", "ai", "sketch", "fig", "xd", "indd", "afdesign", "afphoto", "blend"},
    "Calendar & Contacts": {"ics", "vcf"},
}

_EXT_TO_CATEGORY = {ext: cat for cat, exts in EXTENSION_RULES.items() for ext in exts}


def categorize(item: Item) -> str | None:
    """The folder name for this item, or None if no rule recognizes it."""
    for pattern, category in NAME_RULES:
        if pattern.search(item.name):
            return category
    return _EXT_TO_CATEGORY.get(item.ext.lstrip("."))
