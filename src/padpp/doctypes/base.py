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


class DocTypeHandler(Protocol):
    doc_type: DocType
    base_sensitivity: Sensitivity
    keywords: dict[str, int]
    fields: tuple[FieldSpec, ...]
    uses_llm: bool

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        """Every field in `fields`, with the value None when it isn't found."""
        ...

    def check(self, fields: dict[str, Field]) -> list[Issue]: ...

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        """The parts of the document's text worth sending to an LLM to fill `missing`."""
        ...
