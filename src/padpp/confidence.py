"""How far to trust a value, and which values still need work. Stubs; Task 8 fills them."""

from padpp.models import Field, Issue, Source

ASK_LLM = 0.6
REVIEW = 0.75
LLM_CAP = 0.7


def base_confidence(source: Source, word_confidence: float) -> float:
    raise NotImplementedError


def after_checks(fields: dict[str, Field], issues: list[Issue]) -> dict[str, Field]:
    raise NotImplementedError


def gaps(fields: dict[str, Field], handler) -> list[str]:
    raise NotImplementedError
