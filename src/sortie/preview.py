"""Show a plan as a readable before/after tree."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .planner import Move, Plan


def _origin(move: Move) -> str:
    parent = move.src.parent
    return "" if not parent.parts else f"   <- from {parent.as_posix()}/"


def render_plan(plan: Plan, max_per_folder: int | None = 8) -> str:
    lines: list[str] = [f"Plan for {plan.root}  (mode: {plan.mode})", ""]

    by_folder: dict[str, list[Move]] = defaultdict(list)
    for move in plan.moves:
        by_folder[move.dst.parent.as_posix()].append(move)
    new = {f.casefold() for f in plan.new_folders}

    if not plan.moves:
        lines.append("  Nothing to move. This folder already looks organized.")
    for folder in plan.folders:
        moves = sorted(by_folder[folder], key=lambda m: m.dst.name.casefold())
        tag = "new folder" if folder.casefold() in new else "existing folder"
        lines.append(f"  {folder}/   ({tag}, {len(moves)} file{'s' if len(moves) != 1 else ''} coming in)")
        note = plan.note_for(folder)
        if note:
            lines.append(f"     \"{note}\"")
        shown = moves if max_per_folder is None else moves[:max_per_folder]
        hidden = len(moves) - len(shown)
        for i, move in enumerate(shown):
            last = i == len(shown) - 1 and hidden == 0
            branch = "└─" if last else "├─"
            renamed = "" if move.dst.name == move.src.name else f"   (renamed: name was taken)"
            lines.append(f"     {branch} {move.dst.name}{_origin(move)}{renamed}")
        if hidden:
            lines.append(f"     └─ ... and {hidden} more (use --show-all to list them)")
        lines.append("")

    if plan.left_in_place:
        lines.append("Left where they are:")
        lines.extend(_limited([f"  • {rel.as_posix()}: {why}" for rel, why in plan.left_in_place], max_per_folder))
        lines.append("")
    if plan.protected:
        lines.append("Protected, never touched:")
        lines.extend(f"  • {rel.as_posix()}/: {why}" for rel, why in plan.protected)
        lines.append("")
    if plan.skipped:
        lines.append("Skipped:")
        lines.extend(_limited([f"  • {rel.as_posix()}: {why}" for rel, why in plan.skipped], max_per_folder))
        lines.append("")

    lines.append(summary_line(plan))
    return "\n".join(lines)


def _limited(lines: list[str], limit: int | None) -> list[str]:
    if limit is None or len(lines) <= limit:
        return lines
    return lines[:limit] + [f"  ... and {len(lines) - limit} more"]


def summary_line(plan: Plan) -> str:
    parts = [f"{len(plan.moves)} file(s) to move into {len(plan.folders)} folder(s)"
             f" ({len(plan.new_folders)} new)"]
    if plan.already_in_place:
        parts.append(f"{plan.already_in_place} already in the right place")
    if plan.kept_in_user_folders:
        parts.append(f"{plan.kept_in_user_folders} kept in your existing folders")
    if plan.left_in_place:
        parts.append(f"{len(plan.left_in_place)} left where they are")
    if plan.protected:
        parts.append(f"{len(plan.protected)} protected folder(s)")
    return "Summary: " + "; ".join(parts) + "."
