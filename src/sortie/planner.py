"""Turn a scan into a plan: which file goes to which folder. Nothing moves here.

Modes:
  respect (default)  keep the folders the user already made. Only loose files
                     in the top folder, and files inside generic folders such
                     as "untitled folder" or "Misc", get organized.
  full               reorganize every file from every subfolder.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .categories import categorize as rule_categorize
from .scanner import Item, ScanResult

MODES = ("respect", "full")

GENERIC_FOLDER = re.compile(
    r"^(untitled folder|new folder|misc|miscellaneous|stuff|temp|tmp|unsorted|"
    r"random|various|other|to sort|sort me)( \d+| \(\d+\))?$",
    re.I,
)


@dataclass(frozen=True)
class Move:
    src: Path       # relative to the organized folder
    dst: Path       # relative to the organized folder
    category: str


@dataclass
class Plan:
    root: Path
    mode: str
    moves: list[Move] = field(default_factory=list)
    already_in_place: int = 0
    kept_in_user_folders: int = 0
    left_in_place: list[tuple[Path, str]] = field(default_factory=list)  # (rel, reason)
    protected: list[tuple[Path, str]] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    existing_folders: set[str] = field(default_factory=set)  # top-level names, as on disk
    folder_notes: dict[str, str] = field(default_factory=dict)  # folder -> what goes in it

    def note_for(self, folder: str) -> str | None:
        wanted = folder.casefold()
        return next((note for name, note in self.folder_notes.items() if name.casefold() == wanted), None)

    @property
    def folders(self) -> list[str]:
        """Destination folders, e.g. "Images" or "Finance/Taxes 2025"."""
        return sorted({m.dst.parent.as_posix() for m in self.moves}, key=str.casefold)

    @property
    def new_folders(self) -> list[str]:
        return [f for f in self.folders if not (self.root / f).is_dir()]


def is_generic_folder(name: str) -> bool:
    return bool(GENERIC_FOLDER.match(name.strip()))


def _is_candidate(item: Item, mode: str) -> bool:
    if mode == "full":
        return True
    parents = item.rel.parent.parts
    return not parents or any(is_generic_folder(p) for p in parents)


def build_plan(
    scan: ScanResult,
    mode: str = "respect",
    min_group: int = 2,
    categorize: Callable[[Item], str | None] = rule_categorize,
    leave_reason: Callable[[Item], str] | None = None,
) -> Plan:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    root = scan.root
    plan = Plan(root=root, mode=mode, protected=list(scan.protected), skipped=list(scan.skipped))

    plan.existing_folders = set(_subfolders(root).values())

    # Group by destination folder; "images" and "Images" land in the same one.
    groups: dict[str, list[Item]] = defaultdict(list)
    folder_for: dict[str, Path] = {}
    for item in scan.items:
        if not _is_candidate(item, mode):
            plan.kept_in_user_folders += 1
            continue
        category = categorize(item)
        if category is None:
            reason = leave_reason(item) if leave_reason else "unrecognized file type"
            plan.left_in_place.append((item.rel, reason))
            continue
        folder = resolve_folder(root, category)
        key = folder.as_posix().casefold()
        folder_for.setdefault(key, folder)
        groups[key].append(item)

    claimed: set[str] = set()  # destination paths already promised, casefolded
    for key in sorted(groups):
        items, folder = groups[key], folder_for[key]
        if len(items) < min_group and not (root / folder).is_dir():
            for item in items:
                plan.left_in_place.append(
                    (item.rel, f"only {len(items)} file(s) for \"{folder.as_posix()}\"; "
                               f"a new folder needs at least {min_group}")
                )
            continue
        for item in items:
            if item.rel.parent.as_posix().casefold() == key:
                plan.already_in_place += 1
                continue
            dst = unique_destination(root, folder / item.name, claimed)
            claimed.add(dst.as_posix().casefold())
            plan.moves.append(Move(src=item.rel, dst=dst, category=folder.as_posix()))

    return plan


def _subfolders(directory: Path) -> dict[str, str]:
    """Visible subfolders of `directory`: casefolded name -> name as on disk."""
    found: dict[str, str] = {}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
                    found[entry.name.casefold()] = entry.name
    except OSError:
        pass
    return found


def resolve_folder(root: Path, folder: str) -> Path:
    """`folder` (e.g. "finance/taxes 2025") with each existing level spelled as on disk."""
    resolved = Path()
    exists = True
    for part in Path(folder).parts:
        if exists:
            on_disk = _subfolders(root / resolved).get(part.casefold())
            if on_disk:
                resolved /= on_disk
                continue
            exists = False
        resolved /= part
    return resolved


def unique_destination(root: Path, rel: Path, claimed: set[str] | None = None) -> Path:
    """`rel`, or "name (2).ext", "name (3).ext"... if that name is taken on disk or in the plan."""
    claimed = claimed or set()

    def taken(candidate: Path) -> bool:
        return candidate.as_posix().casefold() in claimed or os.path.lexists(root / candidate)

    if not taken(rel):
        return rel
    stem, suffix = rel.stem, rel.suffix
    n = 2
    while True:
        candidate = rel.with_name(f"{stem} ({n}){suffix}")
        if not taken(candidate):
            return candidate
        n += 1
