import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import TempFolderTest, make_tree, snapshot  # noqa: E402

from sortie.executor import NothingToUndo, apply_plan, list_runs, undo_last  # noqa: E402
from sortie.ignore import IgnoreRules  # noqa: E402
from sortie.planner import build_plan  # noqa: E402
from sortie.preview import render_plan  # noqa: E402
from sortie.safety import UnsafeFolderError, check_folder  # noqa: E402
from sortie.scanner import scan  # noqa: E402

MESSY = {
    "beach.jpg": "img1",
    "dog.png": "img2",
    "Screenshot 2025-01-02 at 10.00.00.png": "shot1",
    "Screenshot 2025-01-03 at 11.00.00.png": "shot2",
    "report.pdf": "pdf1",
    "notes.txt": "txt1",
    "budget.xlsx": "xls1",
    "mystery.qqq": "unknown",
    "song.mp3": "only one audio file",
    "untitled folder/holiday.jpg": "img3",
    "untitled folder/letter.docx": "doc1",
    "Thesis/chapter1.docx": "thesis",
    "Thesis/figure.png": "thesis-fig",
    "MyApp/.git/HEAD": "ref",
    "MyApp/main.py": "print('hi')",
    ".hidden.jpg": "hidden",
}


def plan_for(root, **kwargs):
    return build_plan(scan(root, IgnoreRules.load(root)), **kwargs)


class ScanTests(TempFolderTest):
    def test_skips_hidden_and_protects_code_projects(self):
        make_tree(self.root, MESSY)
        result = scan(self.root)
        names = {i.rel.as_posix() for i in result.items}
        self.assertNotIn(".hidden.jpg", names)
        self.assertNotIn("MyApp/main.py", names)
        self.assertIn(("MyApp", "code project (contains .git)"),
                      [(p.as_posix(), r) for p, r in result.protected])
        self.assertIn("Thesis/chapter1.docx", names)

    def test_symlinks_are_skipped_not_followed(self):
        make_tree(self.root, {"real/a.jpg": "x"})
        os.symlink(self.root / "real", self.root / "link")
        result = scan(self.root)
        self.assertEqual([i.rel.as_posix() for i in result.items], ["real/a.jpg"])
        self.assertEqual([p.as_posix() for p, _ in result.skipped], ["link"])

    def test_app_bundles_are_one_item(self):
        make_tree(self.root, {"Tool.app/Contents/Info.plist": "x"})
        result = scan(self.root)
        self.assertEqual([(i.rel.as_posix(), i.is_package) for i in result.items], [("Tool.app", True)])

    def test_ignore_file(self):
        make_tree(self.root, {**MESSY, ".sortieignore": "# keep\nuntitled folder/\n*.pdf\n"})
        names = {i.rel.as_posix() for i in scan(self.root, IgnoreRules.load(self.root)).items}
        self.assertNotIn("report.pdf", names)
        self.assertFalse(any(n.startswith("untitled folder/") for n in names))


class PlanTests(TempFolderTest):
    def test_respect_mode_keeps_user_folders(self):
        make_tree(self.root, MESSY)
        plan = plan_for(self.root)
        moved = {m.src.as_posix(): m.dst.as_posix() for m in plan.moves}
        self.assertEqual(moved["beach.jpg"], "Images/beach.jpg")
        self.assertEqual(moved["untitled folder/holiday.jpg"], "Images/holiday.jpg")  # generic folder
        self.assertEqual(moved["Screenshot 2025-01-02 at 10.00.00.png"],
                         "Screenshots/Screenshot 2025-01-02 at 10.00.00.png")
        self.assertNotIn("Thesis/chapter1.docx", moved)          # user's own folder kept
        self.assertNotIn("mystery.qqq", moved)                   # unknown type left alone
        self.assertNotIn("song.mp3", moved)                      # below --min-group
        self.assertEqual(plan.kept_in_user_folders, 2)

    def test_full_mode_includes_subfolders(self):
        make_tree(self.root, MESSY)
        moved = {m.src.as_posix() for m in plan_for(self.root, mode="full").moves}
        self.assertIn("Thesis/chapter1.docx", moved)
        self.assertNotIn("MyApp/main.py", moved)                 # still protected

    def test_name_collisions_get_numbered(self):
        make_tree(self.root, {"a.jpg": "1", "untitled folder/a.jpg": "2", "Images/a.jpg": "0"})
        dsts = sorted(m.dst.as_posix() for m in plan_for(self.root).moves)
        self.assertEqual(dsts, ["Images/a (2).jpg", "Images/a (3).jpg"])

    def test_reuses_existing_folder_regardless_of_case(self):
        make_tree(self.root, {"images/old.jpg": "0", "new.jpg": "1"})
        plan = plan_for(self.root)
        self.assertEqual([m.dst.as_posix() for m in plan.moves], ["images/new.jpg"])
        self.assertEqual(plan.new_folders, [])


    def test_two_level_folders_reuse_existing_spelling(self):
        make_tree(self.root, {"Finance/old.pdf": "0", "a.pdf": "1", "b.pdf": "2"})
        plan = build_plan(scan(self.root), categorize=lambda item: "finance/Taxes 2025")
        self.assertEqual(sorted(m.dst.as_posix() for m in plan.moves),
                         ["Finance/Taxes 2025/a.pdf", "Finance/Taxes 2025/b.pdf"])
        self.assertEqual(plan.folders, ["Finance/Taxes 2025"])
        self.assertEqual(plan.new_folders, ["Finance/Taxes 2025"])
        apply_plan(plan)
        self.assertTrue((self.root / "Finance/Taxes 2025/a.pdf").is_file())
        undo_last(self.root)
        self.assertEqual(sorted(p.name for p in (self.root / "Finance").iterdir()), ["old.pdf"])


class ApplyUndoTests(TempFolderTest):
    def test_apply_then_undo_restores_everything(self):
        make_tree(self.root, MESSY)
        before = snapshot(self.root)
        result = apply_plan(plan_for(self.root, mode="full"))
        self.assertFalse(result.failed)
        after = snapshot(self.root)
        self.assertEqual(sorted(before.values()), sorted(after.values()))  # nothing lost or duplicated
        self.assertNotEqual(before, after)
        self.assertFalse((self.root / "untitled folder").exists())       # emptied folder removed

        undo = undo_last(self.root)
        self.assertEqual(undo.problems, [])
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse((self.root / "Images").exists())                # created folder removed
        self.assertTrue((self.root / "untitled folder").is_dir())
        with self.assertRaises(NothingToUndo):
            undo_last(self.root)

    def test_never_overwrites_file_that_appears_after_planning(self):
        make_tree(self.root, {"a.jpg": "mine", "b.jpg": "other"})
        plan = plan_for(self.root)
        make_tree(self.root, {"Images/a.jpg": "appeared later"})
        apply_plan(plan)
        self.assertEqual((self.root / "Images/a.jpg").read_text(), "appeared later")
        self.assertEqual((self.root / "Images/a (2).jpg").read_text(), "mine")

    def test_undo_skips_files_the_user_moved_since(self):
        make_tree(self.root, {"a.jpg": "1", "b.jpg": "2"})
        apply_plan(plan_for(self.root))
        (self.root / "Images/a.jpg").rename(self.root / "elsewhere.jpg")
        undo = undo_last(self.root)
        self.assertEqual(undo.restored, 1)
        self.assertEqual(len(undo.problems), 1)
        self.assertTrue((self.root / "elsewhere.jpg").exists())

    def test_history(self):
        make_tree(self.root, {"a.jpg": "1", "b.jpg": "2"})
        apply_plan(plan_for(self.root))
        runs = list_runs(self.root)
        self.assertEqual((len(runs), runs[0].moves, runs[0].complete, runs[0].undone), (1, 2, True, False))


class PreviewTests(TempFolderTest):
    def test_shows_folders_origins_and_notes(self):
        make_tree(self.root, {"a.jpg": "1", "untitled folder/b.jpg": "2", "x.qqq": "?"})
        plan = plan_for(self.root)
        plan.folder_notes = {"images": "Photos and pictures"}
        text = render_plan(plan)
        self.assertIn("Images/   (new folder, 2 files coming in)", text)
        self.assertIn('"Photos and pictures"', text)
        self.assertIn("b.jpg   <- from untitled folder/", text)
        self.assertIn("x.qqq: unrecognized file type", text)


class SafetyTests(TempFolderTest):
    def test_refuses_dangerous_folders(self):
        for folder in [Path("/"), Path.home(), Path("/System"), Path.home() / "Library"]:
            if folder.exists():
                with self.assertRaises(UnsafeFolderError, msg=str(folder)):
                    check_folder(folder)

    def test_refuses_code_project_root(self):
        make_tree(self.root, {"proj/.git/HEAD": "x"})
        with self.assertRaises(UnsafeFolderError):
            check_folder(self.root / "proj")

    def test_accepts_normal_folder(self):
        self.assertEqual(check_folder(self.root), self.root)


if __name__ == "__main__":
    unittest.main()
