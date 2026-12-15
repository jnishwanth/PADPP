"""What every LLM connector looks like to the gateway."""

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class Reply:
    """What a model said, and how many tokens it counted in and out (for the audit)."""

    text: str
    input_tokens: int
    output_tokens: int


class LlmProvider(Protocol):
    name: str
    # Where the text goes. The policy decides by this, so a connector must say it truly.
    zone: Literal["local", "external"]

    def complete(self, prompt: str, schema: dict, timeout: float) -> Reply:
        """Ask once. A connector that cannot reach its model raises ConnectionError or
        TimeoutError, which the gateway tries again; anything else it raises is not retried."""
        ...
