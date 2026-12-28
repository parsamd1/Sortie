"""Create a messy sample folder to try the organizer on, without risking real files.

    python3 scripts/make_demo_folder.py demo-downloads
"""

import sys
from pathlib import Path

FILES = [
    "IMG_2041.jpg", "IMG_2042.jpg", "beach-sunset.png", "profile photo.heic",
    "Screenshot 2026-11-02 at 09.14.33.png", "Screenshot 2026-11-05 at 17.40.01.png",
    "Screen Recording 2026-11-06 at 12.00.00.mov", "Screen Recording 2026-11-07 at 08.30.00.mov",
    "Invoice_March.pdf", "lease-agreement.pdf", "cover letter.docx", "meeting notes.txt",
    "budget 2026.xlsx", "contacts-export.csv", "quarterly review.pptx",
    "podcast-episode-12.mp3", "voice memo.m4a", "birthday.mp4",
    "project-backup.zip", "photos-archive.tar.gz", "Zoom.pkg", "VSCode.dmg",
    "script.py", "random-data.qqq",
    "untitled folder/old-scan.pdf", "untitled folder/IMG_0007.jpg",
    "Taxes 2025/W2.pdf", "Taxes 2025/receipts.xlsx",
    "Website/package.json", "Website/index.js",
]


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-downloads")
    if target.exists() and any(target.iterdir()):
        print(f"{target} already exists and is not empty; pick another name.")
        return 1
    for rel in FILES:
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"sample content of {rel}\n")
    print(f"Created a messy demo folder with {len(FILES)} files at {target.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
