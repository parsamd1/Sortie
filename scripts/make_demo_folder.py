"""Create a messy sample folder to try Sortie on, without risking real files.

    python3 scripts/make_demo_folder.py demo-downloads

The files have realistic (made-up) contents: PDFs and text files always;
real Word documents and photos with camera dates too when the optional
packages are installed (pip install -e ".[ai]"). Everything about them is
fictional.
"""

import sys
from pathlib import Path

# name -> text inside it
FILES = {
    # Apartment paperwork
    "lease-agreement.pdf": "Residential Lease Agreement. Apartment 4B, 12 Elm Street. "
                           "Term: 12 months starting June 1, 2026. Monthly rent: 1,850 USD.",
    "untitled folder/old-scan.pdf": "Lease renewal notice for Apartment 4B, 12 Elm Street. "
                                    "Please confirm renewal by April 30, 2026.",
    "Invoice_March.pdf": "City Power and Light. Invoice 2041. Electricity bill for March 2026, "
                         "Apartment 4B, 12 Elm Street. Amount due: 84.20 USD.",
    "renters-insurance.txt": "Renters insurance policy summary. Insured address: 12 Elm Street, Apt 4B.",
    # Job hunt
    "cover letter.docx": "Dear Hiring Manager, I am applying for the Product Designer role at "
                         "Northwind Studio. I have five years of experience designing mobile apps.",
    "resume-2026.docx": "Resume. Product Designer. Experience: Senior Designer at Contoso, 2022 to 2026. "
                        "Skills: user research, prototyping, Figma.",
    "interview-prep.md": "Interview prep for Northwind Studio: questions to ask, portfolio pieces to show.",
    # Website redesign project
    "meeting notes.txt": "Website redesign kickoff. Decisions: new homepage layout, launch in September. "
                         "Next: wireframes by Friday.",
    "homepage-wireframe-notes.md": "Website redesign: homepage wireframe v2. Hero section, three feature "
                                   "cards, signup form.",
    "redesign-timeline.csv": "task,owner,due\nwireframes,Sam,2026-08-01\nvisual design,Ari,2026-08-15",
    # Italy trip
    "flight-confirmation.pdf": "Flight confirmation. New York JFK to Rome FCO, July 12, 2026. "
                               "Return July 20, 2026. Booking reference QX7P2L.",
    "Rome hotel booking.pdf": "Booking confirmation: Hotel Roma Centro, July 12 to 16, 2026. 2 guests.",
    "italy-itinerary.txt": "Italy trip: Rome July 12-16, Florence July 16-20. Colosseum tickets booked.",
    # Photos (real images with camera dates when Pillow is installed; HEIC like newer iPhones)
    "IMG_2041.jpg": "", "IMG_2042.HEIC": "", "IMG_2043.HEIC": "",
    "untitled folder/IMG_0007.jpg": "",
    "Screenshot 2026-11-02 at 09.14.33.png": "", "Screenshot 2026-11-05 at 17.40.01.png": "",
    # Odds and ends
    "budget 2026.xlsx": "", "podcast-episode-12.mp3": "", "voice memo.m4a": "",
    "Zoom.pkg": "", "VSCode.dmg": "", "project-backup.zip": "", "random-data.qqq": "",
    # Already organized by the user: Sortie should leave these alone
    "Taxes 2025/W2.pdf": "Form W-2 Wage and Tax Statement 2025. Employer: Contoso.",
    "Taxes 2025/receipts.txt": "Deductible receipts 2025: home office desk, software subscriptions.",
    # A code project: protected, never touched
    "Website/package.json": '{"name": "my-site", "version": "1.0.0"}',
    "Website/index.js": "console.log('hello');",
}

PHOTO_DATES = {
    "IMG_2041.jpg": "2026:07:13 10:22:05", "IMG_2042.HEIC": "2026:07:14 18:40:11",
    "IMG_2043.HEIC": "2026:07:17 12:03:47", "untitled folder/IMG_0007.jpg": "2026:07:18 09:15:00",
}


def minimal_pdf(text: str) -> bytes:
    """A tiny valid one-page PDF showing `text` (ASCII), built without any library."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 11 Tf 50 750 Td ({safe}) Tj ET".encode("ascii", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def write_docx(path: Path, text: str) -> bool:
    try:
        import docx
    except ImportError:
        return False
    document = docx.Document()
    document.core_properties.author = "Demo User"
    for sentence in text.split(". "):
        document.add_paragraph(sentence.strip())
    document.save(str(path))
    return True


def write_photo(path: Path, rel: str) -> bool:
    try:
        from PIL import Image
        if path.suffix.lower() == ".heic":
            import pillow_heif
            pillow_heif.register_heif_opener()
    except ImportError:
        return False
    image = Image.new("RGB", (320, 240), (90, 140, 200))
    exif = Image.Exif()
    if rel in PHOTO_DATES:
        exif[271], exif[272] = "Apple", "iPhone 16"
        exif.get_ifd(0x8769)[36867] = PHOTO_DATES[rel]
    image.save(path, exif=exif)
    return True


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-downloads")
    if target.exists() and any(target.iterdir()):
        print(f"{target} already exists and is not empty; pick another name.")
        return 1
    real_docs = real_photos = True
    for rel, text in FILES.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            path.write_bytes(minimal_pdf(text))
        elif suffix == ".docx":
            if not write_docx(path, text):
                real_docs = False
                path.write_text(text + "\n")
        elif suffix in (".jpg", ".png", ".heic"):
            if not write_photo(path, rel):
                real_photos = False
                path.write_text("sample image\n")
        else:
            path.write_text((text or f"sample content of {rel}") + "\n")
    print(f"Created a messy demo folder with {len(FILES)} files at {target.resolve()}")
    if not (real_docs and real_photos):
        print('Tip: install the optional packages (pip install -e ".[ai]") for real Word files and photos.')
    return 0


if __name__ == "__main__":
    sys.exit(main())
