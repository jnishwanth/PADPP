"""The rules for spreadsheets: the type of each column, and which columns hold personal data.

A column is personal when its heading says so (the words are in config/languages/) or when at
least half of its filled cells are, whole, the shape of an ID. When it is personal, every cell
of it is hidden. Nothing here asks an LLM, and nothing needs to.
"""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from padpp.doctypes.base import parse_value
from padpp.languages import available_languages, get_language
from padpp.models import Kind, Table
from padpp.values.ids import find_ids

# Kinds of ID that a whole cell can be. A PIN code is left out: six digits mean it only with
# words around them.
_ID_KINDS = {Kind.AADHAAR, Kind.PAN, Kind.GSTIN, Kind.IFSC, Kind.PHONE, Kind.EMAIL}
# No ID is longer than this, so a longer cell is not looked at (and the scan stays quick).
_LONGEST_ID = 50
_WORDS = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class Column:
    name: str
    value_type: str  # int, amount, date or text
    kind: Kind | None  # set when the column holds personal data


def describe_columns(table: Table, languages: Path | None = None) -> list[Column]:
    """Each column with its type and, when it is personal, what kind of data it holds."""
    headings = _heading_words(languages)
    return [
        Column(
            name,
            _value_type(filled),
            _kind_by_heading(name, headings) or _kind_by_values(filled),
        )
        for name, filled in zip(
            table.columns,
            ([row[n] for row in table.rows if row[n]] for n in range(len(table.columns))),
            strict=True,
        )
    ]


def _value_type(values: list[str]) -> str:
    # Every filled cell must be one, so a stray "n/a" makes the column text, which is safe.
    for value_type in ("int", "amount", "date"):
        if values and all(parse_value(value_type, value) is not None for value in values):
            return value_type
    return "text"


def _heading_words(languages: Path | None) -> dict[Kind, list[tuple[str, ...]]]:
    found: dict[Kind, list[tuple[str, ...]]] = {}
    for code in available_languages(languages):
        for kind, phrases in get_language(code, languages).column_headings.items():
            found.setdefault(Kind(kind), []).extend(tuple(_WORDS.findall(p)) for p in phrases)
    return found


def _kind_by_heading(name: str, headings: dict[Kind, list[tuple[str, ...]]]) -> Kind | None:
    words = _WORDS.findall(name.casefold())
    for kind, phrases in headings.items():
        for phrase in phrases:
            # The phrase's words, whole and side by side, somewhere in the heading.
            if any(tuple(words[i : i + len(phrase)]) == phrase for i in range(len(words))):
                return kind
    return None


def _kind_by_values(values: list[str]) -> Kind | None:
    kinds = Counter()
    for value in values:
        if len(value) > _LONGEST_ID:
            continue
        kinds.update(
            {
                f.kind
                for f in find_ids(value)
                if f.kind in _ID_KINDS and f.start == 0 and f.end == len(value)
            }
        )
    if not kinds:
        return None
    kind, count = kinds.most_common(1)[0]
    return kind if 2 * count >= len(values) else None
