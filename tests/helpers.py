import os
import tempfile
import unittest
from pathlib import Path


def make_tree(root: Path, files: dict[str, str]) -> None:
    """Create files (path -> content). A path ending in '/' makes an empty folder."""
    for rel, content in files.items():
        path = root / rel
        if rel.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def snapshot(root: Path) -> dict[str, str]:
    """Every file under root (excluding our history folder) -> its content."""
    result = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".sortie"]
        for name in filenames:
            path = Path(dirpath) / name
            result[path.relative_to(root).as_posix()] = path.read_text()
    return result


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()
