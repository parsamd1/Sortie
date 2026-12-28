"""Refuse to organize folders where moving files would do damage."""

from __future__ import annotations

from pathlib import Path

from .scanner import protected_reason


class UnsafeFolderError(Exception):
    pass


def check_folder(folder: Path) -> Path:
    """Return the folder's real path, or raise UnsafeFolderError explaining why not."""
    folder = folder.expanduser()
    if not folder.exists():
        raise UnsafeFolderError(f"{folder} does not exist.")
    if not folder.is_dir():
        raise UnsafeFolderError(f"{folder} is a file, not a folder.")
    resolved = folder.resolve()
    home = Path.home().resolve()

    never_exactly = {
        Path("/"), home, Path("/Users"), Path("/Volumes"), Path("/private"),
        Path("/private/var"), Path("/var"), Path("/opt"), Path("/cores"),
    }
    never_inside = [
        Path("/System"), Path("/Library"), Path("/Applications"), Path("/usr"),
        Path("/bin"), Path("/sbin"), Path("/etc"), Path("/private/etc"),
        home / "Library", home / "Applications",
    ]
    if resolved in never_exactly:
        raise UnsafeFolderError(
            f"{resolved} is too broad to organize. Pick a specific folder, like ~/Downloads."
        )
    for blocked in never_inside:
        if resolved == blocked or resolved.is_relative_to(blocked):
            raise UnsafeFolderError(
                f"{resolved} is a system or app folder. Moving files there can break your Mac or your apps."
            )
    reason = protected_reason(resolved)
    if reason:
        raise UnsafeFolderError(
            f"{resolved} is a {reason}. Rearranging its files would break it."
        )
    return resolved
