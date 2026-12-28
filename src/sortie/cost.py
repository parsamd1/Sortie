"""Estimate and track what an AI run costs, in US dollars.

Prices are Anthropic's list prices per million tokens (December 2026). They
are only used for estimates shown to the person; Anthropic's bill is what
counts. Check https://platform.claude.com/docs/en/about-claude/pricing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .ai_planner import SYSTEM_PROMPT, Usage, build_request
from .summarize import FileSummary

# model -> (input $, output $) per million tokens
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}

CHARS_PER_TOKEN = 3.0          # cautious: real text is usually closer to 4
OUTPUT_TOKENS_PER_FILE = 20    # {"id": 12, "folder": "Taxes 2025"}
THINKING_TOKENS_PER_BATCH = 3000  # reasoning before answering, billed as output
FOLDER_LIST_TOKENS_PER_BATCH = 300  # later batches repeat the folders chosen so far


@dataclass
class Estimate:
    input_tokens: int
    output_tokens: int
    dollars: float | None  # None when the model's price isn't known

    def describe(self) -> str:
        tokens = f"~{self.input_tokens:,} tokens in, ~{self.output_tokens:,} out"
        if self.dollars is None:
            return f"{tokens} (price unknown for this model)"
        return f"{approx_dollars(self.dollars)} ({tokens})"


def tokens_in(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def price(model: str, usage: Usage) -> float | None:
    if model not in PRICES:
        return None
    per_input, per_output = PRICES[model]
    return (usage.input_tokens * per_input + usage.output_tokens * per_output) / 1_000_000


def estimate(
    summaries: list[FileSummary],
    model: str,
    batch_size: int,
    existing_folders: list[str] | None = None,
    mode: str = "respect",
    instructions: str | None = None,
) -> Estimate:
    usage = Usage()
    batches = [summaries[i:i + batch_size] for i in range(0, len(summaries), batch_size)]
    for index, batch in enumerate(batches):
        request = build_request(batch, existing_folders or [], {}, mode, instructions)
        usage.input_tokens += tokens_in(SYSTEM_PROMPT) + tokens_in(request)
        if index > 0:
            usage.input_tokens += FOLDER_LIST_TOKENS_PER_BATCH
        usage.output_tokens += THINKING_TOKENS_PER_BATCH + OUTPUT_TOKENS_PER_FILE * len(batch)
    return Estimate(usage.input_tokens, usage.output_tokens, price(model, usage))


def format_dollars(amount: float) -> str:
    if amount < 0.01:
        return "less than $0.01"
    return f"${amount:,.2f}"


def approx_dollars(amount: float) -> str:
    """"about $0.31", or "less than $0.01" (never "about less than $0.01")."""
    text = format_dollars(amount)
    return text if amount < 0.01 else f"about {text}"
