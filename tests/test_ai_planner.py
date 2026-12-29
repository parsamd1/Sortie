import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import TempFolderTest, make_tree, snapshot  # noqa: E402

from sortie.ai_planner import (  # noqa: E402
    AIError, AIPlan, ClaudeClient, Usage, check_plan, clean_folder_name, plan_with_ai,
)
from sortie.executor import apply_plan, undo_last  # noqa: E402
from sortie.planner import build_plan  # noqa: E402
from sortie.scanner import scan  # noqa: E402
from sortie.summarize import summarize  # noqa: E402


class FakeClient:
    """Stands in for Claude: answers from a function of the request, records every request."""

    def __init__(self, answer):
        self.answer = answer
        self.requests: list[str] = []

    def ask(self, system, user):
        self.requests.append(user)
        return self.answer(user), Usage(input_tokens=1000, output_tokens=100)


def by_keyword(rules: dict[str, str]):
    """Answer: put each file whose line contains a keyword into that keyword's folder."""
    def answer(user):
        # Each file is a "[id] ..." line, optionally followed by indented lines (its text).
        blocks: dict[int, str] = {}
        current = None
        for line in user.splitlines():
            if line.startswith("["):
                current = int(line[1:line.index("]")])
                blocks[current] = line
            elif current is not None and line.startswith("     "):
                blocks[current] += "\n" + line
        assignments, folders = [], {}
        for file_id, block in blocks.items():
            folder = next((f for word, f in rules.items() if word in block), "")
            assignments.append({"id": file_id, "folder": folder})
            if folder:
                folders[folder] = f"Files about {folder}"
        return {"folders": [{"name": n, "description": d} for n, d in folders.items()],
                "assignments": assignments}
    return answer


class PlanWithAITests(TempFolderTest):
    def summaries(self):
        return summarize(scan(self.root).items)

    def test_batches_share_folder_names(self):
        make_tree(self.root, {"a.txt": "tax return 2025", "b.txt": "tax receipt", "c.txt": "tax form"})
        client = FakeClient(by_keyword({"tax": "Taxes 2025"}))
        plan = plan_with_ai(self.summaries(), client, batch_size=2)
        self.assertEqual(len(client.requests), 2)
        self.assertIn("Taxes 2025: Files about Taxes 2025", client.requests[1])  # told about batch 1
        self.assertEqual(set(plan.assignments.values()), {"Taxes 2025"})
        self.assertEqual(plan.usage.input_tokens, 2000)

    def test_contents_and_instructions_reach_the_request(self):
        make_tree(self.root, {"notes.txt": "Kickoff for the website redesign"})
        client = FakeClient(by_keyword({}))
        plan_with_ai(self.summaries(), client, instructions="Group by project", existing_folders=["Work"])
        request = client.requests[0]
        self.assertIn("Kickoff for the website redesign", request)
        self.assertIn("Group by project", request)
        self.assertIn("- Work", request)
        self.assertIn("<files>", request)

    def test_off_limits_folders_reach_the_request(self):
        make_tree(self.root, {"notes.txt": "homepage wireframe"})
        client = FakeClient(by_keyword({}))
        plan_with_ai(self.summaries(), client, off_limits=["Website"])
        self.assertIn("Off-limits folders", client.requests[0])
        self.assertIn("- Website", client.requests[0])
        plan_with_ai(self.summaries(), client)
        self.assertNotIn("Off-limits", client.requests[1])

    def test_stopping_early_leaves_the_rest_in_place(self):
        make_tree(self.root, {"a.txt": "tax", "b.txt": "tax", "c.txt": "tax"})
        summaries = self.summaries()
        plan = plan_with_ai(summaries, FakeClient(by_keyword({"tax": "Taxes"})),
                            batch_size=2, on_batch=lambda p: False)
        self.assertEqual((plan.batches_done, plan.batches_total), (1, 2))
        decisions = check_plan(plan, summaries, self.root, set())
        self.assertEqual(decisions.reasons[Path("c.txt")], "not planned: the run stopped early")


class CheckPlanTests(TempFolderTest):
    def test_doubtful_decisions_keep_files_in_place(self):
        make_tree(self.root, {f"{n}.txt": n for n in "abcdef"} | {"Blocker": "a file, not a folder"})
        summaries = summarize(scan(self.root).items)
        ids = {s.item.name: s.id for s in summaries}
        plan = AIPlan(assignments={
            ids["a.txt"]: "Notes",
            ids["b.txt"]: "",                  # AI: no good folder
            ids["c.txt"]: "../outside",        # unsafe name
            ids["d.txt"]: "MyApp/src",         # protected folder
            ids["e.txt"]: "Blocker",           # a file is in the way
            # f.txt: not assigned at all
        }, batches_done=1, batches_total=1)
        decisions = check_plan(plan, summaries, self.root, blocked={"myapp"})
        self.assertEqual(decisions.folder_by_rel, {Path("a.txt"): "Notes"})
        reasons = {rel.name: why for rel, why in decisions.reasons.items()}
        self.assertIn("no good folder", reasons["b.txt"])
        self.assertIn("unusable folder name", reasons["c.txt"])
        self.assertIn("protected", reasons["d.txt"])
        self.assertIn("in the way", reasons["e.txt"])
        self.assertIn("didn't place", reasons["f.txt"])

    def test_nested_protected_and_ignored_folders_are_blocked(self):
        make_tree(self.root, {"a.txt": "a", "b.txt": "b", "c.txt": "c"})
        summaries = summarize(scan(self.root).items)
        ids = {s.item.name: s.id for s in summaries}
        plan = AIPlan(assignments={ids["a.txt"]: "Projects/MyApp",   # nested protected folder
                                   ids["b.txt"]: "thesis",           # ignored, different case
                                   ids["c.txt"]: "Projects"},        # parent of a protected folder: fine
                      batches_done=1, batches_total=1)
        decisions = check_plan(plan, summaries, self.root, blocked={"Projects/MyApp", "Thesis"})
        self.assertEqual(decisions.folder_by_rel, {Path("c.txt"): "Projects"})
        self.assertIn("protected or ignored", decisions.reasons[Path("a.txt")])
        self.assertIn("protected or ignored", decisions.reasons[Path("b.txt")])

    def test_clean_folder_name(self):
        self.assertEqual(clean_folder_name(" Finance / Taxes  2025 "), "Finance/Taxes 2025")
        self.assertEqual(clean_folder_name("tab\there"), "tab here")  # whitespace is tidied, not rejected
        for bad in ["", "..", "/abs", ".hidden", "a/b/c", "x:y", "a\\b", "bell\x07"]:
            self.assertIsNone(clean_folder_name(bad), bad)


class EndToEndTests(TempFolderTest):
    def test_ai_plan_moves_files_and_undo_restores(self):
        make_tree(self.root, {
            "scan1.txt": "Lease agreement for apartment 4B",
            "scan2.txt": "Lease renewal notice",
            "draft.txt": "Chapter one of my novel",
            "draft2.txt": "Chapter two of my novel",
            "random.txt": "grocery list",
        })
        before = snapshot(self.root)
        result = scan(self.root)
        summaries = summarize(result.items)
        plan = plan_with_ai(summaries, FakeClient(by_keyword({"Lease": "Home/Lease", "Chapter": "Novel"})))
        decisions = check_plan(plan, summaries, self.root, set())
        file_plan = build_plan(result, categorize=decisions.categorize, leave_reason=decisions.leave_reason)
        self.assertEqual(sorted(m.dst.as_posix() for m in file_plan.moves),
                         ["Home/Lease/scan1.txt", "Home/Lease/scan2.txt", "Novel/draft.txt", "Novel/draft2.txt"])
        self.assertEqual(file_plan.left_in_place, [(Path("random.txt"), "the AI found no good folder for it")])
        apply_plan(file_plan)
        undo_last(self.root)
        self.assertEqual(snapshot(self.root), before)


@unittest.skipUnless(importlib.util.find_spec("anthropic"), "anthropic not installed")
class ClaudeClientTests(unittest.TestCase):
    """ClaudeClient against a fake SDK object: checks the request and how answers are handled."""

    def make(self, *messages, model="claude-opus-5-6"):
        calls = []
        replies = iter(messages)

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def get_final_message(self):
                return next(replies)

        def stream(**kwargs):
            calls.append(kwargs)
            return Stream()

        sdk = SimpleNamespace(messages=SimpleNamespace(stream=stream),
                              beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
        return ClaudeClient(model=model, client=sdk), calls

    @staticmethod
    def message(stop_reason="end_turn", data=None):
        text = json.dumps(data if data is not None else {"folders": [], "assignments": []})
        return SimpleNamespace(stop_reason=stop_reason,
                               content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=50, output_tokens=7,
                                                     cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))

    def test_request_shape_and_parsing(self):
        data = {"folders": [{"name": "A", "description": "d"}], "assignments": [{"id": 1, "folder": "A"}]}
        client, calls = self.make(self.message(data=data))
        answer, usage = client.ask("system", "user")
        self.assertEqual(answer, data)
        self.assertEqual((usage.input_tokens, usage.output_tokens), (50, 7))
        call = calls[0]
        self.assertEqual(call["model"], "claude-opus-5-6")
        self.assertEqual(call["fallbacks"], "default")
        self.assertEqual(call["output_config"]["effort"], "medium")
        self.assertEqual(call["output_config"]["format"]["type"], "json_schema")

    def test_no_fallbacks_for_models_without_them(self):
        client, calls = self.make(self.message(), model="claude-haiku-5-5")
        client.ask("s", "u")
        self.assertNotIn("fallbacks", calls[0])

    def test_schema_failure_is_retried_once(self):
        client, calls = self.make(self.message("schema_enforcement_failed"), self.message())
        client.ask("s", "u")
        self.assertEqual(len(calls), 2)

    def test_refusal_and_cutoff_become_plain_errors(self):
        for stop_reason, words in [("refusal", "safety filter"), ("max_tokens", "cut off")]:
            client, _ = self.make(self.message(stop_reason))
            with self.assertRaisesRegex(AIError, words):
                client.ask("s", "u")


if __name__ == "__main__":
    unittest.main()
