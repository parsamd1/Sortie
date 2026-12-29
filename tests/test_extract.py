import importlib.util
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import TempFolderTest, make_tree, minimal_pdf  # noqa: E402

from sortie import extract as extract_module  # noqa: E402
from sortie.extract import extract  # noqa: E402
from sortie.scanner import scan  # noqa: E402


def has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


class ExtractTests(TempFolderTest):
    def item(self, name: str):
        return next(i for i in scan(self.root).items if i.name == name)

    def test_text_file_is_tidied_and_cut(self):
        make_tree(self.root, {"notes.txt": "Budget    review\n\n\n\nfor Q3 " + "x" * 5000})
        content = extract(self.item("notes.txt"), max_chars=40)
        self.assertTrue(content.text.startswith("Budget review\nfor Q3"))
        self.assertLessEqual(len(content.text), 42)  # 40 + " …"
        self.assertIsNone(content.note)

    def test_binary_disguised_as_text(self):
        (self.root / "data.txt").write_bytes(b"ab\x00\x01cd")
        self.assertIn("binary", extract(self.item("data.txt")).note)

    def test_unknown_type_is_not_read(self):
        make_tree(self.root, {"thing.qqq": "secret"})
        content = extract(self.item("thing.qqq"))
        self.assertEqual(content.text, "")
        self.assertIn("aren't read", content.note)

    def test_large_and_cloud_and_package_files_are_not_opened(self):
        make_tree(self.root, {"big.txt": "hello", "Tool.app/Contents/x": "x"})
        big = self.item("big.txt")
        self.assertIn("larger than", extract(big, max_bytes=2).note)
        self.assertIn("iCloud", extract(replace(big, is_cloud_placeholder=True)).note)
        self.assertIn("package", extract(self.item("Tool.app")).note)

    @unittest.skipUnless(has("pypdf"), "pypdf not installed")
    def test_pdf_text_and_pages(self):
        (self.root / "invoice.pdf").write_bytes(minimal_pdf("Invoice 2041 Electricity bill"))
        content = extract(self.item("invoice.pdf"))
        self.assertIn("Electricity bill", content.text)
        self.assertEqual(content.details["pages"], "1")

    @unittest.skipUnless(has("pypdf"), "pypdf not installed")
    def test_damaged_pdf_is_reported_not_raised(self):
        make_tree(self.root, {"broken.pdf": "not a pdf"})
        self.assertIn("could not be read", extract(self.item("broken.pdf")).note)

    @unittest.skipUnless(has("docx"), "python-docx not installed")
    def test_word_paragraphs_tables_and_title(self):
        import docx
        document = docx.Document()
        document.core_properties.title = "Cover letter"
        document.add_paragraph("Dear hiring manager,")
        table = document.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Start", "January"
        document.save(str(self.root / "letter.docx"))
        content = extract(self.item("letter.docx"))
        self.assertIn("Dear hiring manager", content.text)
        self.assertIn("Start | January", content.text)
        self.assertEqual(content.details["title"], "Cover letter")

    def save_photo(self, name: str) -> None:
        from PIL import Image
        exif = Image.Exif()
        exif[271], exif[272] = "Apple", "iPhone 16"
        exif.get_ifd(0x8769)[36867] = "2026:07:14 18:22:05"
        exif.get_ifd(0x8825)[2] = (40.0, 26.0, 46.0)  # GPS latitude: must not leak
        Image.new("RGB", (64, 48)).save(self.root / name, exif=exif)

    PHOTO_DETAILS = {"dimensions": "64x48", "date taken": "2026:07:14 18:22:05",
                     "camera": "Apple iPhone 16"}

    @unittest.skipUnless(has("PIL"), "Pillow not installed")
    def test_photo_metadata_without_location(self):
        self.save_photo("IMG_1.jpg")
        self.assertEqual(extract(self.item("IMG_1.jpg")).details, self.PHOTO_DETAILS)

    @unittest.skipUnless(has("PIL") and has("pillow_heif"), "Pillow or pillow-heif not installed")
    def test_iphone_heic_photo_metadata_without_location(self):
        import pillow_heif
        pillow_heif.register_heif_opener()  # only so the test can save one
        self.save_photo("IMG_2.HEIC")
        self.assertEqual(extract(self.item("IMG_2.HEIC")).details, self.PHOTO_DETAILS)

    @unittest.skipUnless(has("PIL"), "Pillow not installed")
    def test_heic_without_pillow_heif_says_what_to_install(self):
        (self.root / "IMG_3.heic").write_bytes(b"\x00\x00\x00\x18ftypheic")
        with mock.patch.dict(sys.modules, {"pillow_heif": None}), \
                mock.patch.object(extract_module, "_heif_ready", False):
            note = extract(self.item("IMG_3.heic")).note
        self.assertIn("pillow-heif", note)


if __name__ == "__main__":
    unittest.main()
