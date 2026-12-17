"""The rules for spreadsheets: the type of each column, and which columns hold personal data.

A column is personal when its heading says so (the words are in config/languages/) or when at
least half of its filled cells are, whole, the shape of an ID. When it is personal, the rules
here leave every cell of it empty: the cells are made from the table itself by
`privacy/tables.py`, which shows each as a token, a mask or nothing, as config/redaction.yaml says
for its kind, and sends the original to the vault. Nothing here asks an LLM, and nothing needs to.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from padpp.confidence import base_confidence
from padpp.doctypes.base import FieldSpec, Handler, parse_value
from padpp.languages import available_languages, get_language
from padpp.models import DocType, Field, Issue, Kind, RawDocument, Sensitivity, Source, Table
from padpp.values.ids import find_ids

# Kinds of ID that a whole cell can be. A PIN code is left out: six digits mean it only with
# words around them.
_ID_KINDS = {Kind.AADHAAR, Kind.PAN, Kind.GSTIN, Kind.IFSC, Kind.PHONE, Kind.EMAIL}
# No ID is longer than this, so a longer cell is not looked at (and the scan stays quick).
_LONGEST_ID = 50
# A whole number a JSON reader keeps exactly (below 2**53). "007" and a 17-digit ID stay text.
_PLAIN_INT = re.compile(r"0|[1-9]\d{0,14}")
DEFAULT_CONFIG = Path(__file__).resolve().parents[4] / "config"


@dataclass(frozen=True)
class Column:
    name: str
    value_type: str  # int, amount, date or text
    kind: Kind | None  # set when the column holds personal data


def _words(text: str) -> tuple[str, ...]:
    """The words of a heading or a config phrase: NFKC and case folded, split at spaces and
    punctuation only. Vowel signs and other marks stay in their word (Devanagari and Tamil
    letters carry them), which `\\w` would not do."""
    words, current = [], []
    for char in unicodedata.normalize("NFKC", text).casefold():
        if unicodedata.category(char)[0] in "LMN":
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return tuple(words)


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
            found.setdefault(Kind(kind), []).extend(_words(p) for p in phrases)
    return found


def _kind_by_heading(name: str, headings: dict[Kind, list[tuple[str, ...]]]) -> Kind | None:
    words = _words(name)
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


class StructuredData(Handler):
    doc_type = DocType.STRUCTURED_DATA
    base_sensitivity = Sensitivity.INTERNAL
    # A table is told by the file it came from (see classify), not by words in it.
    keywords: dict[str, int] = {}  # noqa: RUF012
    uses_llm = False
    fields = (
        FieldSpec("row_count", "int", required=False),
        FieldSpec("columns", "text", required=False),
        FieldSpec("rows", "text", required=False),
    )

    def __init__(self, languages: Path | None = None):
        # None reads the language files that come with the code.
        self.languages = languages or DEFAULT_CONFIG / "languages"

    def for_config(self, config: Path) -> "StructuredData":
        """What `handlers_for` calls: this type, made to read that folder's language files."""
        return StructuredData(Path(config) / "languages")

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        table = doc.table
        if table is None:
            return {spec.name: Field(None, 0.0, Source.deterministic) for spec in self.fields}
        columns = describe_columns(table, self.languages)
        # A personal column is empty here, so no original passes through the fields. hide_in_table
        # fills it from the table, as the rules for its kind say.
        rows = [
            [
                None if column.kind else _cell(cell, column.value_type)
                for cell, column in zip(row, columns, strict=True)
            ]
            for row in table.rows
        ]
        listed = [
            {
                "name": column.name,
                "value_type": column.value_type,
                "kind": str(column.kind) if column.kind else None,
            }
            for column in columns
        ]
        trust = base_confidence(Source.deterministic, 1.0)
        return {
            "row_count": Field(len(rows), trust, Source.deterministic),
            "columns": Field(listed, trust, Source.deterministic),
            "rows": Field(rows, trust, Source.deterministic),
        }

    def check(self, fields: dict[str, Field]) -> list[Issue]:
        return []

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        return []  # nothing is ever sent to an LLM

    def hidden_kinds(self, fields: dict[str, Field]) -> set[Kind]:
        """The kinds of data in the columns that were hidden, so that they raise the level."""
        listed = fields["columns"].value or []
        return {Kind(column["kind"]) for column in listed if column["kind"]}


def _cell(text: str, value_type: str) -> object:
    if not text:
        return None
    if value_type == "int" and _PLAIN_INT.fullmatch(text):
        return int(text)
    return text
