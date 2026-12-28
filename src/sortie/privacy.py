"""Ask for consent before AI mode is first used on a folder.

Consent is stored per folder in <folder>/.sortie/ai-consent.json, together
with the version of the privacy notice that was accepted. When the notice
changes (NOTICE_VERSION goes up), Sortie asks again.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

NOTICE_VERSION = 1  # keep in step with the version at the top of PRIVACY.md
CONSENT_FILE = Path(".sortie") / "ai-consent.json"
FULL_NOTICE = Path(__file__).resolve().parents[2] / "PRIVACY.md"

SUMMARY = """\
──────────────────────────── Sortie privacy notice ────────────────────────────
AI mode lets Anthropic's Claude AI read summaries of files in:

    {folder}

For each file Sortie is about to organize, it sends:
  • the file's name and its path inside this folder
  • its type, size and dates, plus document titles/authors and photo dates/cameras
{contents_line}
It never sends whole files, pictures, photo locations, files inside your own
folders (in the default mode), or anything in protected or ignored folders.

Summaries go only to Anthropic, through your own API key and billed to your
account. Sortie's authors receive nothing. Anthropic says it doesn't train on
API data by default and deletes it within 30 days, with some exceptions.

{full_notice}
───────────────────────────────────────────────────────────────────────────────"""

CONTENTS_LINE = "  • the beginning of its text (about 1,500 characters) for text, PDF and Word files\n"
NAMES_ONLY_LINE = "  • (you chose --names-only: no file contents will be read or sent)\n"


def has_consent(root: Path) -> bool:
    try:
        record = json.loads((root / CONSENT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return record.get("notice_version") == NOTICE_VERSION


def record_consent(root: Path) -> None:
    path = root / CONSENT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "notice_version": NOTICE_VERSION,
        "accepted": datetime.now().isoformat(timespec="seconds"),
    }, indent=2) + "\n", encoding="utf-8")


def render_summary(root: Path, names_only: bool) -> str:
    if FULL_NOTICE.is_file():
        full = f"Full notice: {FULL_NOTICE}"
    else:
        full = "Full notice: PRIVACY.md in Sortie's GitHub repository."
    return SUMMARY.format(
        folder=root,
        contents_line=NAMES_ONLY_LINE if names_only else CONTENTS_LINE,
        full_notice=full,
    )


def ensure_consent(root: Path, names_only: bool, accept: bool = False) -> bool:
    """True if AI mode may be used on `root`; asks (once per folder) if needed."""
    if has_consent(root):
        return True
    print(render_summary(root, names_only))
    if accept:
        print("Accepted with --accept-privacy-notice.")
        record_consent(root)
        return True
    if not sys.stdin.isatty():
        print("To agree, run this in a terminal, or add --accept-privacy-notice.", file=sys.stderr)
        return False
    try:
        answer = input('Type "yes" to agree and continue, or anything else to stop: ')
    except EOFError:
        return False
    if answer.strip().lower() != "yes":
        print("Not agreed. Nothing was read or sent.")
        return False
    record_consent(root)
    print("Thanks. Sortie won't ask again for this folder unless the notice changes.\n")
    return True
