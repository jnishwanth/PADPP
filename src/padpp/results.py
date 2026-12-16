"""What a finished document looks like, as stored and as sent (the brief, section 4.6).

A stored result holds tokens and masks, never an original. Each field also keeps a private
`token`, so a user who may see real values can get them from the vault. Nobody else is sent it.
A spreadsheet's `rows` field has many cells and so keeps `cells`: for each personal column, the
token of each of its cells, in row order. Private in the same way.
"""

import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

from padpp.models import DocType, Issue, Sensitivity
from padpp.privacy.clean_text import CleanText


def json_value(value: object) -> object:
    """A value as the result writes it. Dates are ISO text and amounts are text with two
    decimals, so that no digit is lost. Counts and readings stay numbers."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list | tuple):
        return [json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    raise TypeError("a value the result cannot write")


@dataclass(frozen=True)
class Shown:
    """One field as it is shown: the value is already a token, a mask or a plain value."""

    value: object
    confidence: float
    source: str
    needs_review: bool
    token: str | None = None
    # (column number, the token of each row's cell or None) for a table's personal columns.
    cells: tuple[tuple[int, tuple[str | None, ...]], ...] = ()

    def to_json(self, private: bool) -> dict:
        body = {
            "value": self.value,
            "confidence": round(self.confidence, 4),
            "source": self.source,
            "needs_review": self.needs_review,
        }
        if private and self.token is not None:
            body["token"] = self.token
        if private and self.cells:
            body["cells"] = [{"column": n, "tokens": list(t)} for n, t in self.cells]
        return body


@dataclass
class Result:
    document_id: str
    document_type: DocType
    sensitivity: Sensitivity
    fields: dict[str, Shown]
    warnings: list[Issue] = field(default_factory=list)
    validation_errors: list[Issue] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    # The text for an LLM. Never stored or sent in a reply: it is for the code that asks the
    # gateway. None when it could not be made safely.
    clean_text: CleanText | None = field(default=None, repr=False, compare=False)

    def to_json(self, private: bool = False) -> dict:
        """The reply. `private=True` is for the database only: it keeps each field's token."""
        return {
            "document_id": self.document_id,
            "status": "completed",
            "document_type": str(self.document_type),
            "sensitivity_level": str(self.sensitivity),  # the name: json would write a number
            "extracted_fields": nest(
                {name: shown.to_json(private) for name, shown in self.fields.items()}
            ),
            "warnings": [_issue(i) for i in self.warnings],
            "validation_errors": [_issue(i) for i in self.validation_errors],
            "processing_trace": self.trace,
        }

    @classmethod
    def from_json(cls, body: dict) -> "Result":
        return cls(
            document_id=body["document_id"],
            document_type=DocType(body["document_type"]),
            sensitivity=Sensitivity.from_name(body["sensitivity_level"]),
            fields={
                name: Shown(
                    leaf["value"],
                    leaf["confidence"],
                    leaf["source"],
                    leaf["needs_review"],
                    leaf.get("token"),
                    tuple((c["column"], tuple(c["tokens"])) for c in leaf.get("cells", ())),
                )
                for name, leaf in _flatten(body["extracted_fields"]).items()
            },
            warnings=[Issue(i["code"], tuple(i["fields"])) for i in body["warnings"]],
            validation_errors=[
                Issue(i["code"], tuple(i["fields"])) for i in body["validation_errors"]
            ],
            trace=body["processing_trace"],
        )


def _issue(issue: Issue) -> dict:
    return {"code": issue.code, "fields": list(issue.fields)}


_TOKEN = re.compile(r"<[A-Z_]+_\d+>")


def rehydrate(result: Result, originals: dict[str, str]) -> Result:
    """The result with real values put back by token. A token the vault no longer has (its
    entry expired) is left as it is. The result passed in is not changed.

    A field with a token of its own gets that value. Written words with tokens inside them (a
    deed's boundary) get each token replaced where it stands."""
    fields = {name: _restored(shown, originals) for name, shown in result.fields.items()}
    return replace(result, fields=fields)


def _restored(shown: Shown, originals: dict[str, str]) -> Shown:
    if shown.cells and isinstance(shown.value, list):
        grid = [list(row) for row in shown.value]
        for column, tokens in shown.cells:
            for row, token in zip(grid, tokens, strict=True):
                if token in originals:
                    row[column] = originals[token]
        return replace(shown, value=grid)
    if shown.token is not None:
        return replace(shown, value=originals[shown.token]) if shown.token in originals else shown
    if isinstance(shown.value, str) and "<" in shown.value:
        value = _TOKEN.sub(lambda found: originals.get(found[0], found[0]), shown.value)
        return replace(shown, value=value)
    return shown


def nest(flat: dict) -> dict:
    """Turn `sellers.0.name` into {"sellers": [{"name": ...}]}. A name's parts that are whole
    numbers make a list, which must start at 0 and have no gaps."""
    root: dict = {}
    for name, leaf in flat.items():
        parts = name.split(".")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                raise ValueError("a name is both a value and a group")  # noqa: TRY004
        if parts[-1] in node:
            raise ValueError("a name is both a value and a group")
        node[parts[-1]] = leaf
    return _lists(root)


def _lists(node: object) -> object:
    # A field is a dict with a "value" in it, and is not looked into.
    if not isinstance(node, dict) or "value" in node:
        return node
    children = {key: _lists(child) for key, child in node.items()}
    if children and all(key.isdecimal() for key in children):
        if sorted(map(int, children)) != list(range(len(children))):
            raise ValueError("a list has a gap")
        return [children[str(i)] for i in range(len(children))]
    return children


def _flatten(tree: object, prefix: str = "") -> dict[str, dict]:
    """The reverse of nest: a leaf is a dict that has a "value"."""
    if isinstance(tree, dict) and "value" in tree:
        return {prefix: tree}
    found: dict[str, dict] = {}
    children = tree.items() if isinstance(tree, dict) else enumerate(tree)
    for key, child in children:
        found |= _flatten(child, f"{prefix}.{key}" if prefix else str(key))
    return found
