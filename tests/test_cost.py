import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import TempFolderTest, make_tree  # noqa: E402

from sortie.ai_planner import Usage  # noqa: E402
from sortie.cost import approx_dollars, estimate, format_dollars, price  # noqa: E402
from sortie.scanner import scan  # noqa: E402
from sortie.summarize import summarize  # noqa: E402


class CostTests(TempFolderTest):
    def test_price_from_usage(self):
        usage = Usage(input_tokens=1_000_000, output_tokens=100_000)
        self.assertAlmostEqual(price("claude-opus-5-6", usage), 4.00 + 2.00)
        self.assertAlmostEqual(price("claude-haiku-5-5", usage), 0.10 + 0.05)
        self.assertIsNone(price("some-future-model", usage))

    def test_estimate_grows_with_files_and_batches(self):
        make_tree(self.root, {f"note{i}.txt": "meeting notes " * 100 for i in range(10)})
        summaries = summarize(scan(self.root).items)
        one = estimate(summaries, "claude-opus-5-6", batch_size=10)
        two = estimate(summaries, "claude-opus-5-6", batch_size=5)
        self.assertGreater(one.input_tokens, 10 * 1400 // 3)  # excerpts dominate
        self.assertGreater(two.input_tokens, one.input_tokens)  # system prompt sent twice
        self.assertGreater(two.output_tokens, one.output_tokens)
        self.assertLess(estimate(summaries, "claude-haiku-5-5", 10).dollars, one.dollars)
        self.assertIn("price unknown", estimate(summaries, "mystery-model", 10).describe())

    def test_format_dollars(self):
        self.assertEqual(format_dollars(0.004), "less than $0.01")
        self.assertEqual(format_dollars(1234.5), "$1,234.50")
        self.assertEqual(approx_dollars(0.31), "about $0.31")
        self.assertEqual(approx_dollars(0.004), "less than $0.01")


if __name__ == "__main__":
    unittest.main()
