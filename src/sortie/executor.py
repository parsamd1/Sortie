"""Carry out a plan, and undo it later.

Safety rules:
  * Files are only ever moved (renamed) inside the organized folder. Never
    copied, never deleted, never overwritten.
  * Every step is written to a history file *as it happens*, in
    <folder>/.sortie/history/. If the program is interrupted, the
    steps already taken can still be undone.
  * Folders left empty by the moves are removed. The only file deleted is
    .DS_Store, which Finder recreates on its own. Undo recreates the folders.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .planner import Move, Plan, unique_destination

HISTORY_DIR = Path(".sortie") / "history"
JOURNAL_SUFFIX = ".jsonl"
UNDONE_SUFFIX = ".undone.jsonl"
FINDER_LITTER = {".DS_Store"}


# --------------------------------------------------------------------------
# History (journal)
# --------------------------------------------------------------------------

class Journal:
    """Append-only log of the steps of one run, one JSON object per line."""

    def __init__(self, path: Path):
        self.path = path
        self._fh = path.open("a", encoding="utf-8")

    @classmethod
    def start(cls, root: Path, mode: str) -> "Journal":
        history = root / HISTORY_DIR
        history.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        journal = cls(history / f"{stamp}{JOURNAL_SUFFIX}")
        journal.write(type="header", version=1, created=datetime.now().isoformat(timespec="seconds"),
                      root=str(root), mode=mode)
        return journal

    def write(self, **record) -> None:
        self._fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fh.flush()

    def close(self, **footer) -> None:
        self.write(type="footer", **footer)
        os.fsync(self._fh.fileno())
        self._fh.close()


@dataclass
class RunInfo:
    path: Path
    created: str
    mode: str
    moves: int
    complete: bool
    undone: bool


def _read_journal(path: Path) -> list[dict]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            break  # a line cut off by a crash; everything before it is valid
    return records


def list_runs(root: Path) -> list[RunInfo]:
    history = root / HISTORY_DIR
    if not history.is_dir():
        return []
    runs = []
    for path in sorted(history.glob(f"*{JOURNAL_SUFFIX}")):
        records = _read_journal(path)
        header = next((r for r in records if r.get("type") == "header"), {})
        runs.append(RunInfo(
            path=path,
            created=header.get("created", "?"),
            mode=header.get("mode", "?"),
            moves=sum(1 for r in records if r.get("type") == "move"),
            complete=any(r.get("type") == "footer" for r in records),
            undone=path.name.endswith(UNDONE_SUFFIX),
        ))
    return runs


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------

@dataclass
class ApplyResult:
    moved: list[Move] = field(default_factory=list)   # with the final destination
    failed: list[tuple[Move, str]] = field(default_factory=list)
    removed_folders: list[Path] = field(default_factory=list)
    journal: Path | None = None


def apply_plan(plan: Plan, on_progress: Callable[[int, int], None] | None = None) -> ApplyResult:
    root = plan.root
    result = ApplyResult()
    if not plan.moves:
        return result

    journal = Journal.start(root, plan.mode)
    result.journal = journal.path
    source_dirs: set[Path] = set()
    try:
        for index, move in enumerate(plan.moves, start=1):
            src = root / move.src
            if not os.path.lexists(src):
                result.failed.append((move, "the file is no longer there"))
                continue
            try:
                _make_dirs(root, move.dst.parent, journal)
                # Re-check right before moving: never overwrite anything.
                dst_rel = unique_destination(root, move.dst)
                os.rename(src, root / dst_rel)
            except OSError as exc:
                result.failed.append((move, exc.strerror or str(exc)))
                continue
            journal.write(type="move", src=move.src.as_posix(), dst=dst_rel.as_posix())
            result.moved.append(Move(src=move.src, dst=dst_rel, category=move.category))
            source_dirs.add(move.src.parent)
            if on_progress:
                on_progress(index, len(plan.moves))

        result.removed_folders = _remove_emptied_dirs(root, source_dirs, journal)
    finally:
        journal.close(moved=len(result.moved), failed=len(result.failed))
    return result


def _make_dirs(root: Path, rel_dir: Path, journal: Journal) -> None:
    current = Path()
    for part in rel_dir.parts:
        current = current / part
        absolute = root / current
        if not os.path.lexists(absolute):
            absolute.mkdir()
            journal.write(type="mkdir", path=current.as_posix())


def _is_effectively_empty(directory: Path) -> bool:
    try:
        return all(name in FINDER_LITTER for name in os.listdir(directory))
    except OSError:
        return False


def _remove_dir_if_empty(directory: Path) -> bool:
    if not directory.is_dir() or directory.is_symlink() or not _is_effectively_empty(directory):
        return False
    try:
        for name in os.listdir(directory):
            (directory / name).unlink()
        directory.rmdir()
        return True
    except OSError:
        return False


def _remove_emptied_dirs(root: Path, source_dirs: set[Path], journal: Journal) -> list[Path]:
    """Remove folders that the moves left empty, deepest first. Never the root itself."""
    candidates: set[Path] = set()
    for rel in source_dirs:
        while rel.parts:  # walk up, stopping before the root
            candidates.add(rel)
            rel = rel.parent
    removed = []
    for rel in sorted(candidates, key=lambda p: len(p.parts), reverse=True):
        if _remove_dir_if_empty(root / rel):
            journal.write(type="rmdir", path=rel.as_posix())
            removed.append(rel)
    return removed


# --------------------------------------------------------------------------
# Undo
# --------------------------------------------------------------------------

@dataclass
class UndoResult:
    run: RunInfo | None = None
    restored: int = 0
    problems: list[str] = field(default_factory=list)


class NothingToUndo(Exception):
    pass


def undo_last(root: Path) -> UndoResult:
    runs = [r for r in list_runs(root) if not r.undone]
    if not runs:
        raise NothingToUndo("There is nothing to undo in this folder.")
    run = runs[-1]
    result = UndoResult(run=run)

    for record in reversed(_read_journal(run.path)):
        kind = record.get("type")
        if kind == "rmdir":
            (root / record["path"]).mkdir(parents=True, exist_ok=True)
        elif kind == "move":
            current, original = root / record["dst"], root / record["src"]
            if not os.path.lexists(current):
                result.problems.append(f"{record['dst']} is missing (moved or deleted since), so it was not restored")
            elif os.path.lexists(original):
                result.problems.append(f"something else is now at {record['src']}, so {record['dst']} was left where it is")
            else:
                try:
                    original.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(current, original)
                    result.restored += 1
                except OSError as exc:
                    result.problems.append(f"could not restore {record['src']}: {exc.strerror or exc}")
        elif kind == "mkdir":
            _remove_dir_if_empty(root / record["path"])  # only if nothing new was put there

    run.path.rename(run.path.with_name(run.path.name[: -len(JOURNAL_SUFFIX)] + UNDONE_SUFFIX))
    run.undone = True
    return result
