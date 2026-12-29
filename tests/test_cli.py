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
from sortie.privacy import CONSENT_FILE, NOTICE_VERSION, has_consent, record_consent  # noqa: E402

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
        record_consent(self.root)  # consent itself is tested in ConsentTests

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

    def test_protected_and_ignored_folders_are_off_limits_not_reusable(self):
        make_tree(self.root, {"Website/package.json": "{}", "Private/diary.txt": "dear diary"})
        run("organize", str(self.root), "--ai", "--yes", "--dry-run", "--exclude", "Private")
        sections = FakeClaude.instances[0].requests[0].split("\n\n")
        reusable = next(p for p in sections if p.startswith("Folders that already exist"))
        off_limits = next(p for p in sections if p.startswith("Off-limits folders"))
        self.assertIn("- Thesis", reusable)
        self.assertNotIn("Website", reusable)
        self.assertNotIn("Private", reusable)
        self.assertIn("- Website", off_limits)
        self.assertIn("- Private", off_limits)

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


class ConsentTests(TempFolderTest):
    def setUp(self):
        super().setUp()
        make_tree(self.root, FILES)
        FakeClaude.instances = []
        patcher = mock.patch.object(cli, "ClaudeClient", FakeClaude)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_consent_means_nothing_is_read_or_sent(self):
        with mock.patch("sys.stdin.isatty", return_value=False):
            code, out = run("organize", str(self.root), "--ai", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("Sortie privacy notice", out)
        self.assertIn(str(self.root), out)
        self.assertEqual(FakeClaude.instances, [])  # not even an API check
        self.assertFalse(has_consent(self.root))

    def test_typing_yes_records_consent_once(self):
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("builtins.input", side_effect=["yes"]) as asked:
            code, out = run("organize", str(self.root), "--ai", "--yes", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(asked.call_count, 1)  # --yes confirms the cost, never the consent
        self.assertTrue(has_consent(self.root))
        code, out = run("organize", str(self.root), "--ai", "--yes", "--dry-run")
        self.assertNotIn("Sortie privacy notice", out)  # not asked again

    def test_anything_but_yes_stops(self):
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("builtins.input", side_effect=["y"]):
            code, out = run("organize", str(self.root), "--ai", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("Nothing was read or sent", out)
        self.assertEqual(FakeClaude.instances, [])

    def test_flag_accepts_for_scripts_and_names_only_is_shown(self):
        code, out = run("organize", str(self.root), "--ai", "--names-only", "--yes",
                        "--dry-run", "--accept-privacy-notice")
        self.assertEqual(code, 0, out)
        self.assertIn("no file contents will be read or sent", out)
        self.assertTrue(has_consent(self.root))

    def test_new_notice_version_asks_again(self):
        (self.root / CONSENT_FILE).parent.mkdir(parents=True, exist_ok=True)
        (self.root / CONSENT_FILE).write_text(f'{{"notice_version": {NOTICE_VERSION - 1}}}')
        self.assertFalse(has_consent(self.root))

    def test_consent_is_per_folder(self):
        record_consent(self.root)
        other = self.root / "elsewhere"
        other.mkdir()
        self.assertFalse(has_consent(other))


if __name__ == "__main__":
    unittest.main()
