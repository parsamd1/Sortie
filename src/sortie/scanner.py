"""Walk a folder and its subfolders, and collect what can safely be organized.

The scanner reads only file-system metadata (names, sizes, dates). It never
opens file contents, so it never triggers iCloud downloads.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .ignore import IgnoreRules

# Files the operating system creates; never organized, never reported.
SYSTEM_FILES = {".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r", ".localized"}

# macOS "packages": folders that Finder shows as a single file. They are moved
# whole, never opened up.
PACKAGE_EXTENSIONS = {
    ".app", ".pages", ".numbers", ".key", ".rtfd", ".bundle", ".pkg", ".mpkg",
    ".plugin", ".prefpane", ".saver", ".playground", ".band", ".logicx",
    ".scptd", ".textbundle",
}

# Folders that break if their insides are rearranged. Left exactly where they are.
PROTECTED_DIR_EXTENSIONS = {
    ".photoslibrary": "Photos library",
    ".musiclibrary": "Music library",
    ".tvlibrary": "TV library",
    ".imovielibrary": "iMovie library",
    ".fcpbundle": "Final Cut Pro library",
    ".lrdata": "Lightroom data",
    ".xcodeproj": "Xcode project",
    ".xcworkspace": "Xcode workspace",
    ".framework": "software framework",
}
PROTECTED_DIR_NAMES = {
    "node_modules": "installed code dependencies",
    "__pycache__": "Python cache",
    "site-packages": "installed Python packages",
}
# A folder containing any of these is a code project (or a Python environment).
PROJECT_MARKERS = (
    ".git", ".hg", ".svn", "package.json", "pyproject.toml", "setup.py",
    "requirements.txt", "Cargo.toml", "go.mod", "pom.xml", "build.gradle",
    "build.gradle.kts", "Gemfile", "composer.json", "CMakeLists.txt",
    "Package.swift", "pyvenv.cfg", "Makefile",
)

# st_flags bit macOS sets on iCloud files that are "in the cloud" only.
SF_DATALESS = 0x40000000


@dataclass(frozen=True)
class Item:
    """A file (or a macOS package) that the organizer may move."""

    path: Path            # absolute path
    rel: Path             # path relative to the organized folder
    size: int | None      # bytes; None for packages (not measured)
    modified: float       # timestamp
    created: float | None # timestamp, when the file system records it
    is_package: bool = False
    is_cloud_placeholder: bool = False

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def ext(self) -> str:
        return self.path.suffix.lower()


@dataclass
class ScanResult:
    root: Path
    items: list[Item] = field(default_factory=list)
    protected: list[tuple[Path, str]] = field(default_factory=list)  # (rel, reason)
    skipped: list[tuple[Path, str]] = field(default_factory=list)    # (rel, reason)


def protected_reason(path: Path) -> str | None:
    """Why a folder must stay intact, or None if it can be organized."""
    suffix = path.suffix.lower()
    if suffix in PROTECTED_DIR_EXTENSIONS:
        return PROTECTED_DIR_EXTENSIONS[suffix]
    if path.name in PROTECTED_DIR_NAMES:
        return PROTECTED_DIR_NAMES[path.name]
    for marker in PROJECT_MARKERS:
        if os.path.lexists(path / marker):
            return f"code project (contains {marker})"
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.lower().endswith((".xcodeproj", ".xcworkspace")):
                    return "Xcode project"
    except OSError:
        pass
    return None


def scan(root: Path, ignore: IgnoreRules | None = None) -> ScanResult:
    root = root.resolve()
    result = ScanResult(root=root)
    _walk(root, root, result, ignore or IgnoreRules())
    return result


def _walk(directory: Path, root: Path, result: ScanResult, ignore: IgnoreRules) -> None:
    try:
        with os.scandir(directory) as it:
            entries = sorted(it, key=lambda e: e.name.casefold())
    except PermissionError:
        result.skipped.append((directory.relative_to(root), "permission denied"))
        return
    except OSError as exc:
        result.skipped.append((directory.relative_to(root), f"could not read ({exc.strerror})"))
        return

    for entry in entries:
        # Hidden files and folders (including our own .sortie history)
        # are never touched.
        if entry.name in SYSTEM_FILES or entry.name.startswith("."):
            continue

        path = Path(entry.path)
        rel = path.relative_to(root)

        if entry.is_symlink():
            result.skipped.append((rel, "shortcut (symbolic link)"))
            continue

        is_dir = entry.is_dir(follow_symlinks=False)
        if ignore.matches(rel, is_dir):
            result.skipped.append((rel, "listed in .sortieignore"))
            continue

        if is_dir:
            if os.path.ismount(path):
                result.skipped.append((rel, "a different disk"))
                continue
            reason = protected_reason(path)
            if reason:
                result.protected.append((rel, reason))
                continue
            if path.suffix.lower() in PACKAGE_EXTENSIONS:
                result.items.append(_make_item(entry, path, rel, is_package=True))
                continue
            _walk(path, root, result, ignore)
        elif entry.is_file(follow_symlinks=False):
            result.items.append(_make_item(entry, path, rel, is_package=False))
        else:
            result.skipped.append((rel, "special system file"))


def _make_item(entry: os.DirEntry, path: Path, rel: Path, is_package: bool) -> Item:
    st = entry.stat(follow_symlinks=False)
    return Item(
        path=path,
        rel=rel,
        size=None if is_package else st.st_size,
        modified=st.st_mtime,
        created=getattr(st, "st_birthtime", None),
        is_package=is_package,
        is_cloud_placeholder=bool(getattr(st, "st_flags", 0) & SF_DATALESS),
    )
