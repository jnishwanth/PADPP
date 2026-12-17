"""What every document type's rules share: field descriptions, reading a printed value, and the
shape a type's handler must have.

Nothing here knows a board, a label or a language's words. Those live in config/.
"""

import re
from dataclasses import dataclass
from typing import Literal, Protocol

from padpp.languages import get_language
from padpp.models import DocType, Field, Issue, Kind, RawDocument, Sensitivity
from padpp.values.dates import parse_date
from padpp.values.numbers import parse_amount, to_ascii_digits

_INT = re.compile(r"\d+(?:,\d+)*")
# A currency mark after an amount: "300.00 Rs". Before it, parse_amount reads it itself.
_TRAILING_MONEY = re.compile(r"\s*(?:rs\.?|inr|₹)$", re.IGNORECASE)


def parse_value(value_type: str, raw: str, language: str = "en") -> object | None:
    """The value as the type says (text, date, amount or int), or None if raw isn't one.

    Dates are `datetime.date`, amounts `Decimal`, whole numbers `int` (a comma between digits
    is fine: 3,192). Text has its runs of white space made single spaces.
    """
    if value_type == "text":
        return " ".join(raw.split()) or None
    if value_type == "date":
        return parse_date(raw, language)
    if value_type == "amount":
        return parse_amount(_TRAILING_MONEY.sub("", raw.strip()))
    if value_type == "int":
        digits = _without_unit(to_ascii_digits(raw).strip(), language)
        return int(digits.replace(",", "")) if _INT.fullmatch(digits) else None
    raise ValueError("unknown value type")


def _without_unit(text: str, language: str) -> str:
    """ "104 kWh" is 104. The unit words are in the language file."""
    number, _, unit = text.rpartition(" ")
    return number if number and unit.casefold() in get_language(language).unit_words else text


@dataclass(frozen=True)
class FieldSpec:
    name: str
    value_type: Literal["text", "date", "amount", "int"]
    required: bool = True
    kind: Kind | None = None  # set for personal values, so the privacy steps hide them
    # A text field can demand a shape (a regular expression its whole text must match), so
    # that a neighbouring label is not mistaken for its value.
    shape: str | None = None
    # True when the shape cannot tell the value from a heading (a name can be any words).
    loose: bool = False

    def read(self, raw: str, language: str = "en") -> object | None:
        if self.shape is not None and not re.fullmatch(self.shape, " ".join(raw.split())):
            return None
        return parse_value(self.value_type, raw, language)


# The optional parts of a handler, which `Handler` gives defaults for. A handler that leaves one
# out gets the default; one that sets a name close to these by mistake fails a test
# (tests/doctypes/test_hooks.py), because a misspelt hook would be skipped without a word.
HOOKS = (
    "summarises",
    "office_addresses_are_public",
    "asked_when_missing",
    "public_values",
    "hidden_kinds",
    "not_charged",
)


class DocTypeHandler(Protocol):
    doc_type: DocType
    base_sensitivity: Sensitivity
    keywords: dict[str, int]
    fields: tuple[FieldSpec, ...]
    uses_llm: bool
    summarises: bool
    office_addresses_are_public: bool
    asked_when_missing: frozenset[str]

    def public_values(self, text: str) -> frozenset[str] | set[str]: ...

    def hidden_kinds(self, fields: dict[str, Field]) -> set[Kind]: ...

    def not_charged(self, fields: dict[str, Field]) -> frozenset[str]: ...

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        """Every field in `fields`, with the value None when it isn't found."""
        ...

    def check(self, fields: dict[str, Field]) -> list[Issue]: ...

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        """The parts of the document's text worth sending to an LLM to fill `missing`."""
        ...


class Handler:
    """The defaults of a handler's optional parts. Every document type's handler inherits this,
    so the pipeline asks each part directly and never guesses a default for a name it cannot
    find. Each default is the one that does least: nothing summarised, nothing public, no
    level raised, nothing asked beyond the required fields."""

    # The pipeline asks an LLM for a summary once the text for it is ready (a notice).
    summarises: bool = False
    # An office's printed address is public, so a model's address naming an office stays shown.
    office_addresses_are_public: bool = False
    # Fields optional to the rules that an LLM is still asked for when they are missing.
    asked_when_missing: frozenset[str] = frozenset()

    def public_values(self, text: str) -> frozenset[str] | set[str]:
        """Values the text prints that are public although the safety net would hide them."""
        return frozenset()

    def hidden_kinds(self, fields: dict[str, Field]) -> set[Kind]:
        """Kinds of personal data hidden in the fields that should raise the level."""
        return set()

    def not_charged(self, fields: dict[str, Field]) -> frozenset[str]:
        """Required fields this document is known never to print, so no LLM is asked for them."""
        return frozenset()


def missing_hooks(handler: object) -> list[str]:
    """The optional parts a handler lacks: it neither inherits `Handler` nor sets them."""
    return [name for name in HOOKS if not hasattr(type(handler), name)]
