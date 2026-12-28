import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import TempFolderTest, make_tree  # noqa: E402
from test_ai_planner import by_keyword  # noqa: E402

from sortie import cli  # noqa: E402
from sortie.ai_planner import AIError, Usage  # noqa: E402

FILES = {
    "lease.txt": "Lease agreement for apartment 4B",
    "renewal.txt": "Lease renewal notice",
    "Thesis/chapter.txt": "Lease law history",  # a user folder: never sent in respect mode
}


class FakeClaude:
    instances: list["FakeClaude"] = []

    def __init__(self, model):
        self.model = model
        self.requests: list[str] = []
        FakeClaude.instances.append(self)

    def check_access(self):
        pass

    def ask(self, system, user):
        self.requests.append(user)
        return by_keyword({"Lease": "Home/Lease"})(user), Usage(input_tokens=2000, output_tokens=300)


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue()


class CliTests(TempFolderTest):
    def setUp(self):
        super().setUp()
        make_tree(self.root, FILES)
        FakeClaude.instances = []
        patcher = mock.patch.object(cli, "ClaudeClient", FakeClaude)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rule_mode_dry_run(self):
        code, out = run("organize", str(self.root), "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Documents/", out)
        self.assertIn("Dry run: nothing was moved.", out)
        self.assertEqual(FakeClaude.instances, [])  # rule mode never creates a Claude client

    def test_ai_mode_plans_shows_cost_and_moves(self):
        code, out = run("organize", str(self.root), "--ai", "--yes")
        self.assertEqual(code, 0, out)
        self.assertIn("Estimated cost: about", out)
        self.assertIn("Claude usage: 2,000 tokens in, 300 out", out)
        self.assertIn("Home/Lease/", out)
        self.assertTrue((self.root / "Home/Lease/lease.txt").is_file())
        self.assertTrue((self.root / "Thesis/chapter.txt").is_file())

    def test_respect_mode_never_sends_files_in_user_folders(self):
        run("organize", str(self.root), "--ai", "--yes", "--dry-run")
        request = FakeClaude.instances[0].requests[0]
        self.assertIn("lease.txt", request)
        self.assertNotIn("chapter.txt", request)
        self.assertNotIn("Lease law history", request)

    def test_names_only_sends_no_contents(self):
        run("organize", str(self.root), "--ai", "--names-only", "--yes", "--dry-run")
        request = FakeClaude.instances[0].requests[0]
        self.assertIn("lease.txt", request)
        self.assertNotIn("apartment 4B", request)

    def test_max_cost_blocks_before_sending(self):
        code, out = run("organize", str(self.root), "--ai", "--yes", "--max-cost", "0.0000001")
        self.assertEqual(code, 1)
        self.assertIn("nothing was sent", out)
        self.assertEqual(FakeClaude.instances[0].requests, [])

    def test_ai_errors_are_reported_and_nothing_moves(self):
        def no_key(self):
            raise AIError("no key found")
        with mock.patch.object(FakeClaude, "check_access", no_key):
            code, out = run("organize", str(self.root), "--ai", "--yes")
        self.assertEqual(code, 4)
        self.assertIn("AI mode stopped: no key found", out)
        self.assertTrue((self.root / "lease.txt").is_file())

    def test_ai_options_need_ai(self):
        code, out = run("organize", str(self.root), "--instructions", "by project")
        self.assertEqual(code, 2)
        self.assertIn("only work together with --ai", out)


if __name__ == "__main__":
    unittest.main()
