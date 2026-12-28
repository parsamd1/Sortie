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

    @property
    def folders(self) -> list[str]:
        return sorted({m.dst.parts[0] for m in self.moves}, key=str.casefold)

    @property
    def new_folders(self) -> list[str]:
        existing = {name.casefold() for name in self.existing_folders}
        return [f for f in self.folders if f.casefold() not in existing]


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
) -> Plan:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    root = scan.root
    plan = Plan(root=root, mode=mode, protected=list(scan.protected), skipped=list(scan.skipped))

    # Top-level folders that already exist, so "images" and "Images" are one folder.
    existing: dict[str, str] = {}
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
                existing[entry.name.casefold()] = entry.name
    plan.existing_folders = set(existing.values())

    groups: dict[str, list[Item]] = defaultdict(list)
    for item in scan.items:
        if not _is_candidate(item, mode):
            plan.kept_in_user_folders += 1
            continue
        category = categorize(item)
        if category is None:
            plan.left_in_place.append((item.rel, "unrecognized file type"))
            continue
        groups[category].append(item)

    claimed: set[str] = set()  # destination paths already promised, casefolded
    for category in sorted(groups, key=str.casefold):
        items = groups[category]
        folder = existing.get(category.casefold(), category)
        if len(items) < min_group and category.casefold() not in existing:
            for item in items:
                plan.left_in_place.append(
                    (item.rel, f"only {len(items)} file(s) for \"{category}\"; "
                               f"a new folder needs at least {min_group}")
                )
            continue
        for item in items:
            if item.rel.parent.as_posix().casefold() == folder.casefold():
                plan.already_in_place += 1
                continue
            dst = unique_destination(root, Path(folder) / item.name, claimed)
            claimed.add(dst.as_posix().casefold())
            plan.moves.append(Move(src=item.rel, dst=dst, category=folder))

    return plan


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
