"""`.sortieignore` support: folders and files the organizer must never touch.

Syntax (a small subset of .gitignore):
    # comment
    Thesis          matches any file or folder named "Thesis", anywhere
    *.tmp           wildcards match against the name
    Work/Clients    a pattern with "/" matches the path from the organized folder
    /Taxes          a leading "/" anchors to the organized folder
    Archive/        a trailing "/" matches folders only
Matching ignores letter case, like macOS does.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

IGNORE_FILE_NAME = ".sortieignore"


class IgnoreRules:
    def __init__(self, patterns: list[str] | None = None):
        self.patterns: list[str] = []
        for raw in patterns or []:
            line = raw.strip()
            if line and not line.startswith("#"):
                self.patterns.append(line)

    @classmethod
    def load(cls, root: Path, extra: list[str] | None = None) -> "IgnoreRules":
        patterns: list[str] = []
        ignore_file = root / IGNORE_FILE_NAME
        if ignore_file.is_file():
            patterns.extend(ignore_file.read_text(encoding="utf-8").splitlines())
        patterns.extend(extra or [])
        return cls(patterns)

    def matches(self, rel: Path, is_dir: bool) -> bool:
        rel_text = rel.as_posix().casefold()
        name = rel.name.casefold()
        for pattern in self.patterns:
            dir_only = pattern.endswith("/")
            pat = pattern.rstrip("/")
            if dir_only and not is_dir:
                continue
            anchored = pat.startswith("/")
            pat = pat.lstrip("/").casefold()
            if anchored or "/" in pat:
                if fnmatchcase(rel_text, pat):
                    return True
            elif fnmatchcase(name, pat):
                return True
        return False
