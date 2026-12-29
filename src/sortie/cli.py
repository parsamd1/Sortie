"""Command-line interface.

    sortie organize <folder> [--mode respect|full] [--dry-run] [--yes]
    sortie organize <folder> --ai [--instructions TEXT] [--max-cost DOLLARS]
    sortie undo <folder>
    sortie history <folder>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

from . import __version__
from .ai_planner import (
    DEFAULT_BATCH_SIZE, DEFAULT_MODEL, AIError, AIPlan, ClaudeClient, check_plan, plan_with_ai,
)
from .cost import approx_dollars, estimate, format_dollars, price
from .executor import NothingToUndo, apply_plan, list_runs, undo_last
from .ignore import IgnoreRules
from .planner import MODES, Plan, build_plan, is_candidate
from .preview import render_plan
from .privacy import ensure_consent
from .safety import UnsafeFolderError, check_folder
from .scanner import ScanResult, scan
from .summarize import summarize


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


def _progress(label: str) -> Callable[[int, int], None]:
    def show(done: int, total: int) -> None:
        if sys.stdout.isatty():
            end = "\n" if done == total else ""
            print(f"\r  {label}... {done}/{total}", end=end, flush=True)
    return show


MAX_OFF_LIMITS = 100  # enough for any real folder; keeps the request small


def _plan_with_ai(args: argparse.Namespace, root: Path, result: ScanResult) -> Plan | None:
    """Ask Claude for a plan. Returns None if the person cancels or the budget says no."""
    candidates = [item for item in result.items if is_candidate(item, args.mode)]
    if not candidates:
        return build_plan(result, mode=args.mode, min_group=args.min_group)

    if not ensure_consent(root, args.names_only, accept=args.accept_privacy_notice):
        return None

    client = ClaudeClient(model=args.model)
    print("Checking your Claude API access...")
    client.check_access()

    if args.names_only:
        print(f"Preparing {len(candidates)} file(s) by name, type and date only (contents not read)...")
    else:
        print(f"Reading {len(candidates)} file(s)...")
    summaries = summarize(candidates, read_contents=not args.names_only, on_progress=_progress("Reading"))
    # Protected and ignored folders are never offered for reuse; Claude is told to stay out of them.
    blocked = {rel.as_posix() for rel, _ in result.protected + result.skipped}
    blocked_names = {b.casefold() for b in blocked}
    existing = sorted((name for name in build_plan(result, mode=args.mode).existing_folders
                       if name.casefold() not in blocked_names), key=str.casefold)
    off_limits = sorted((b for b in blocked if (root / b).is_dir()), key=str.casefold)[:MAX_OFF_LIMITS]

    guess = estimate(summaries, args.model, args.batch_size, existing, args.mode, args.instructions)
    print(f"\nSortie will send summaries of {len(summaries)} file(s) to Claude ({args.model}).")
    print(f"Estimated cost: {guess.describe()}, billed to your own Anthropic account.")
    if args.max_cost is not None and guess.dollars is not None and guess.dollars > args.max_cost:
        print(f"That's above your --max-cost of {format_dollars(args.max_cost)}, so nothing was sent.\n"
              "Try a smaller folder, --names-only, or a cheaper --model.")
        return None
    if not _confirm("Send them to Claude?", args.yes):
        print("Cancelled. Nothing was sent.")
        return None

    print()

    def after_batch(progress: AIPlan) -> bool:
        _progress("Planning with Claude (batch)")(progress.batches_done, progress.batches_total)
        spent = price(args.model, progress.usage)
        if args.max_cost is not None and spent is not None and spent >= args.max_cost \
                and progress.batches_done < progress.batches_total:
            print(f"\n  Stopped early: {format_dollars(spent)} spent, your --max-cost is "
                  f"{format_dollars(args.max_cost)}. Files not yet planned stay where they are.")
            return False
        return True

    ai_plan = plan_with_ai(summaries, client, existing, args.mode, args.instructions,
                           batch_size=args.batch_size, on_batch=after_batch, off_limits=off_limits)
    spent = price(args.model, ai_plan.usage)
    print(f"Claude usage: {ai_plan.usage.input_tokens:,} tokens in, {ai_plan.usage.output_tokens:,} out"
          + (f", {approx_dollars(spent)}" if spent is not None else "") + ".\n")

    decisions = check_plan(ai_plan, summaries, root, blocked)
    plan = build_plan(result, mode=args.mode, min_group=args.min_group,
                      categorize=decisions.categorize, leave_reason=decisions.leave_reason)
    plan.folder_notes = decisions.folders
    return plan


def cmd_organize(args: argparse.Namespace) -> int:
    root = check_folder(Path(args.folder))
    ignore = IgnoreRules.load(root, extra=args.exclude)
    result = scan(root, ignore)
    if args.ai:
        plan = _plan_with_ai(args, root, result)
        if plan is None:
            return 1
    else:
        plan = build_plan(result, mode=args.mode, min_group=args.min_group)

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

    outcome = apply_plan(plan, on_progress=_progress("Moving"))
    print(f"\nDone: moved {len(outcome.moved)} file(s).")
    if outcome.removed_folders:
        print(f"Removed {len(outcome.removed_folders)} folder(s) that were left empty.")
    for move, why in outcome.failed:
        print(f"  ! could not move {move.src.as_posix()}: {why}", file=sys.stderr)
    print(f"Changed your mind? Run:  sortie undo \"{root}\"")
    return 0 if not outcome.failed else 2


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
    ai = p.add_argument_group("AI mode (uses your own Claude API key)")
    ai.add_argument("--ai", action="store_true",
                    help="let Claude group files by what they're about, reading short excerpts of their contents")
    ai.add_argument("--instructions", metavar="TEXT",
                    help='your own wishes for the AI, e.g. "group by project" or "keep invoices by year"')
    ai.add_argument("--names-only", action="store_true",
                    help="send only names, types, sizes and dates; never read file contents")
    ai.add_argument("--max-cost", type=float, metavar="DOLLARS",
                    help="don't spend more than this (checked before starting and after each batch)")
    ai.add_argument("--accept-privacy-notice", action="store_true",
                    help="agree to the privacy notice (PRIVACY.md) without being asked; for scripts")
    ai.add_argument("--model", default=DEFAULT_MODEL, help=f"Claude model to use (default {DEFAULT_MODEL})")
    ai.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, metavar="N",
                    help=f"files per request to Claude (default {DEFAULT_BATCH_SIZE})")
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
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "ai", False) is False and any(
            getattr(args, opt, None)
            for opt in ("instructions", "names_only", "max_cost", "accept_privacy_notice")):
        parser.error("--instructions, --names-only, --max-cost and --accept-privacy-notice "
                     "only work together with --ai")
    if getattr(args, "batch_size", 1) < 1:
        parser.error("--batch-size must be at least 1")
    try:
        return args.func(args)
    except UnsafeFolderError as exc:
        print(f"Refusing to organize: {exc}", file=sys.stderr)
        return 3
    except AIError as exc:
        print(f"\nAI mode stopped: {exc}\nNothing was moved.", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("\nStopped. Anything already moved is recorded; run `sortie undo` to put it back.", file=sys.stderr)
        return 130
