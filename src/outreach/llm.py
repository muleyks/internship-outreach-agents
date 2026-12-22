"""The only place that calls the model, so no agent can spend past the budget."""

from __future__ import annotations

from dataclasses import dataclass

import anthropic
from anthropic.types import Message, Usage

MODEL = "claude-opus-5-6"
MAX_OUTPUT = 8_000

# Dollars per token.
INPUT = 4 / 1_000_000
CACHE_WRITE = 1.25 * INPUT
CACHE_READ = 0.20 / 1_000_000
OUTPUT = 20 / 1_000_000


class BudgetExceeded(Exception):
    pass


@dataclass
class Budget:
    """The most one run may cost, in dollars."""

    limit: float = 1.50
    spent: float = 0.0

    def check(self, input_tokens: int, reserve: float) -> None:
        """Refuse a call that could pass the limit, before any money is spent on it."""
        worst_case = input_tokens * CACHE_WRITE + MAX_OUTPUT * OUTPUT
        if self.spent + worst_case + reserve > self.limit:
            raise BudgetExceeded(f"spent ${self.spent:.2f} of the ${self.limit:.2f} limit")

    def record(self, usage: Usage) -> None:
        self.spent += (
            usage.input_tokens * INPUT
            + (usage.cache_creation_input_tokens or 0) * CACHE_WRITE
            + (usage.cache_read_input_tokens or 0) * CACHE_READ
            + usage.output_tokens * OUTPUT
        )


class Llm:
    def __init__(self, client: anthropic.Anthropic, budget: Budget):
        self._client = client
        self._budget = budget

    def call(
        self, system: str, messages: list, tools: list | None = None, reserve: float = 0
    ) -> Message:
        """Call the model once. `reserve` is money to keep for the steps that come after."""
        request = {"model": MODEL, "system": system, "messages": messages, "tools": tools or []}
        # Counting tokens is free.
        count = self._client.messages.count_tokens(**request)
        self._budget.check(count.input_tokens, reserve)
        response = self._client.messages.create(
            **request,
            max_tokens=MAX_OUTPUT,
            output_config={"effort": "medium"},
            # Each turn resends the whole conversation. The cache makes the repeated part cheap.
            cache_control={"type": "ephemeral"},
        )
        self._budget.record(response.usage)
        return response
