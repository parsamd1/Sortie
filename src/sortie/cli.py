"""Command-line interface.

    sortie organize <folder> [--mode respect|full] [--dry-run] [--yes]
    sortie undo <folder>
    sortie history <folder>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .executor import NothingToUndo, apply_plan, list_runs, undo_last
from .ignore import IgnoreRules
from .planner import MODES, build_plan
from .preview import render_plan
from .safety import UnsafeFolderError, check_folder
from .scanner import scan


def _confirm(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print("Not running in an interactive terminal; add --yes to confirm.", file=sys.stderr)
        return False
    try:
        answer = input(f"{question} [y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")


def cmd_organize(args: argparse.Namespace) -> int:
    root = check_folder(Path(args.folder))
    ignore = IgnoreRules.load(root, extra=args.exclude)
    plan = build_plan(scan(root, ignore), mode=args.mode, min_group=args.min_group)

    print(render_plan(plan, max_per_folder=None if args.show_all else 8))
    if not plan.moves:
        return 0
    if args.dry_run:
        print("\nDry run: nothing was moved.")
        return 0
    print()
    if not _confirm("Move these files now?", args.yes):
        print("Cancelled. Nothing was moved.")
        return 1

    def progress(done: int, total: int) -> None:
        if sys.stdout.isatty():
            print(f"\r  Moving... {done}/{total}", end="", flush=True)

    result = apply_plan(plan, on_progress=progress)
    if sys.stdout.isatty():
        print()
    print(f"\nDone: moved {len(result.moved)} file(s).")
    if result.removed_folders:
        print(f"Removed {len(result.removed_folders)} folder(s) that were left empty.")
    for move, why in result.failed:
        print(f"  ! could not move {move.src.as_posix()}: {why}", file=sys.stderr)
    print(f"Changed your mind? Run:  sortie undo \"{root}\"")
    return 0 if not result.failed else 2


def cmd_undo(args: argparse.Namespace) -> int:
    root = Path(args.folder).expanduser().resolve()
    runs = [r for r in list_runs(root) if not r.undone]
    if not runs:
        print("There is nothing to undo in this folder.")
        return 0
    last = runs[-1]
    print(f"This will put back the {last.moves} file(s) moved on {last.created}.")
    if not _confirm("Undo it?", args.yes):
        print("Cancelled.")
        return 1
    try:
        result = undo_last(root)
    except NothingToUndo as exc:
        print(exc)
        return 0
    print(f"Restored {result.restored} file(s) to where they were.")
    for problem in result.problems:
        print(f"  ! {problem}", file=sys.stderr)
    return 0 if not result.problems else 2


def cmd_history(args: argparse.Namespace) -> int:
    root = Path(args.folder).expanduser().resolve()
    runs = list_runs(root)
    if not runs:
        print("No organizing has been done in this folder yet.")
        return 0
    for run in runs:
        status = "undone" if run.undone else ("done" if run.complete else "interrupted")
        print(f"  {run.created}   {run.moves:>5} file(s)   mode: {run.mode:<8} {status}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sortie",
        description="Sortie: organize a folder's files into sensible subfolders. Shows a preview first; everything can be undone.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("organize", help="preview and organize a folder")
    p.add_argument("folder", help="the folder to organize, e.g. ~/Downloads")
    p.add_argument("--mode", choices=MODES, default="respect",
                   help="respect (default): keep your existing folders and sort loose files. "
                        "full: reorganize every file in every subfolder.")
    p.add_argument("--min-group", type=int, default=2, metavar="N",
                   help="don't create a new folder for fewer than N files (default 2)")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                   help="leave matching files/folders alone (can repeat); also read from .sortieignore")
    p.add_argument("--dry-run", action="store_true", help="only show the plan; move nothing")
    p.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    p.add_argument("--show-all", action="store_true", help="list every file in the preview")
    p.set_defaults(func=cmd_organize)

    u = sub.add_parser("undo", help="put back the files moved by the last organize")
    u.add_argument("folder")
    u.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    u.set_defaults(func=cmd_undo)

    h = sub.add_parser("history", help="list past organize runs in a folder")
    h.add_argument("folder")
    h.set_defaults(func=cmd_history)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UnsafeFolderError as exc:
        print(f"Refusing to organize: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("\nStopped. Anything already moved is recorded; run `sortie undo` to put it back.", file=sys.stderr)
        return 130
