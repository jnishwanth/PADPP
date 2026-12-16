"""What the finder found inside a spreadsheet's text, traced back to its cells.

The finder searched the table's text as a whole, so each finding is a place in that text. The
table puts every cell at a known place (`Table.cell_spans`), which is how a finding is traced
back to the cell it is in. Two steps use that:

- `hide_found_columns`: a column whose cells the finder found to be, whole, personal data (a
  column of names under the heading "ref1") is personal, and is emptied.
- `hide_in_table`: each cell of a personal column becomes what the rules for its kind say (a
  token, a mask or nothing), exactly as a bill's field does, and its original goes to the
  vault through the document's TokenBook. Whatever else the finder found in a cell is replaced there.

A name model reads the table's text as one text and can read two cells as one ID:
"1027<tab>2450.00" (Units, Amount Due) as an Aadhaar. So a model's ID that runs over the edge of
a cell is cut at the edges, and each piece is kept only if it has that ID's shape on its own
(`_by_cell`). A name, an address, or anything another layer found is kept whole.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace

from padpp.models import Field, Finding, Kind, Sensitivity, Source, Table
from padpp.privacy.neutralise import neutralise
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.searched import Searched, check
from padpp.privacy.sensitivity import NOT_PERSONAL
from padpp.privacy.tokens import TokenBook
from padpp.results import Shown
from padpp.values.ids import find_ids

# The kinds whose shape the ID rules know (values/ids.py), so a piece can be checked on its own.
_SHAPED = {Kind.AADHAAR, Kind.PAN, Kind.PHONE, Kind.IFSC, Kind.EMAIL, Kind.GSTIN}


def _by_cell(findings: Sequence[Finding], table: Table, offset: int) -> list[Finding]:
    """The findings, with each model's ID that runs over the edge of a cell cut into its pieces,
    keeping only the pieces that have that ID's shape on their own."""
    spans = list(table.cell_spans(offset))
    starts = [start for _, _, start, _ in spans]
    cells = [table.columns, *table.rows]
    kept = []
    for finding in findings:
        if finding.layer is not Source.local_model or finding.kind not in _SHAPED:
            kept.append(finding)
            continue
        first = max(bisect_right(starts, finding.start) - 1, 0)
        touched = []
        for row, column, start, end in spans[first:]:
            if start >= finding.end:
                break
            if end > finding.start:
                touched.append((row, column, start, end))
        if len(touched) <= 1:
            kept.append(finding)
            continue
        for row, column, start, end in touched:
            a, b = max(finding.start, start), min(finding.end, end)
            piece = cells[row][column][a - start : b - start]
            if any(found.kind is finding.kind for found in find_ids(piece)):
                kept.append(replace(finding, start=a, end=b))
    return kept


class _Found:
    """The findings of a text, ready to be asked which of them touch a stretch of it."""

    def __init__(self, findings: Sequence[Finding]):
        self.all = sorted(findings, key=lambda f: (f.start, f.end))
        self._starts = [f.start for f in self.all]
        self._longest = max((f.end - f.start for f in self.all), default=0)

    def touching(self, start: int, end: int) -> Iterator[Finding]:
        for finding in self.all[bisect_left(self._starts, start - self._longest) :]:
            if finding.start >= end:
                break
            if finding.end > start:
                yield finding


def hide_found_columns(
    fields: dict[str, Field], table: Table, offset: int, findings: Sequence[Finding]
) -> dict[str, Field]:
    """`fields` with each further personal column marked and emptied. A column is personal when,
    in at least half of its filled cells, the finder found personal data in every letter and
    digit but at most one. Part of a cell is not enough: a note that mentions a person is still a note."""
    columns, rows = fields.get("columns"), fields.get("rows")
    if columns is None or rows is None or columns.value is None or rows.value is None:
        return fields
    found = _Found(_by_cell(findings, table, offset))
    filled: Counter[int] = Counter()
    whole: dict[int, Counter] = {}
    for row, column, start, end in table.cell_spans(offset):
        cell = ([table.columns, *table.rows])[row][column]
        if row == 0 or not cell:
            continue
        filled[column] += 1
        if (kind := _whole_kind(cell, start, end, found)) is not None:
            whole.setdefault(column, Counter())[kind] += 1

    listed, grid = [dict(column) for column in columns.value], [list(r) for r in rows.value]
    for column, kinds in whole.items():
        kind = kinds.most_common(1)[0][0]
        if listed[column]["kind"] is None and 2 * sum(kinds.values()) >= filled[column]:
            listed[column]["kind"] = str(kind)
            for row in grid:
                row[column] = None
    return fields | {"columns": replace(columns, value=listed), "rows": replace(rows, value=grid)}


# A name found without its initial ("S. Manimaran" found as "Manimaran") still makes a cell a name,
# so one letter or digit may be left out.
MAY_BE_LEFT = 1


def _whole_kind(cell: str, start: int, end: int, found: _Found):
    """The kind of personal data that covers every letter and digit of the cell but at most one, or None."""
    covered = [False] * len(cell)
    kinds: Counter = Counter()
    for finding in found.touching(start, end):
        if finding.kind in NOT_PERSONAL:
            continue
        kinds[finding.kind] += 1
        for place in range(max(finding.start, start) - start, min(finding.end, end) - start):
            covered[place] = True
    letters = [place for place, char in enumerate(cell) if char.isalnum()]
    if not kinds or sum(not covered[place] for place in letters) > MAY_BE_LEFT:
        return None
    return kinds.most_common(1)[0][0]


def hide_in_table(
    table: Table,
    text: str,
    offset: int,
    shown: dict[str, Shown],
    searched: Searched,
    book: TokenBook,
    rules: RedactionRules,
    level: Sensitivity,
) -> dict[str, Shown]:
    """`shown` with the headings and cells cleaned. `text` is the document's text and `offset`
    is where the table starts in it. Fields the rules did not fill are left as they are, and a
    cell the rules emptied stays empty. A cell of a personal column comes from the table itself,
    since the rules hold none of it, and follows `rules` for the column's kind. The tokens of
    those cells are kept in the `cells` of `rows`, for the vault. When the search was not complete,
    no text cell is shown, except in a personal column, which is a token or a mask anyway."""
    check(searched, text)
    columns, rows = shown.get("columns"), shown.get("rows")
    if columns is None or rows is None or columns.value is None or rows.value is None:
        return shown
    grid = [[column["name"] for column in columns.value], *rows.value]
    if len(grid) != len(table.rows) + 1 or any(len(r) != len(table.columns) for r in grid):
        raise ValueError("the table and its result differ in shape")  # fail closed

    text = neutralise(text)
    found = _Found(_by_cell(searched.findings, table, offset))
    personal = {n: Kind(c["kind"]) for n, c in enumerate(columns.value) if c.get("kind")}
    tokens = {n: [None] * len(table.rows) for n in personal}
    for row, column, start, end in table.cell_spans(offset):
        if row and column in personal:
            original = table.rows[row - 1][column]
            if original:
                kind = personal[column]
                tokens[column][row - 1] = token = book.token_for(kind, original)
                grid[row][column] = _by_rule(kind, original, token, rules, level)
            continue
        if grid[row][column] is None:
            continue
        pieces, at = [], start
        for finding in found.touching(start, end):
            if finding.end <= at:
                continue
            pieces += [
                text[at : max(finding.start, at)],
                _shown(finding, text, book, rules, level),
            ]
            at = min(finding.end, end)
        if pieces:
            grid[row][column] = "".join([*pieces, text[at:end]])
        elif isinstance(grid[row][column], str):
            grid[row][column] = text[start:end]  # the same, with < and > made harmless

    listed = [{**column, "name": name} for column, name in zip(columns.value, grid[0], strict=True)]
    if not searched.ready:
        # A detector is missing, so a name or an address in free text would go unseen. Only the
        # columns that read as numbers, amounts or dates are shown, and the rest are blanked.
        for number, column in enumerate(listed):
            if column["value_type"] == "text" and number not in personal:
                for row in grid[1:]:
                    row[number] = None
    return shown | {
        "columns": replace(columns, value=listed),
        "rows": replace(
            rows, value=grid[1:], cells=tuple((n, tuple(t)) for n, t in tokens.items())
        ),
    }


def _by_rule(kind: Kind, value: str, token: str, rules: RedactionRules, level) -> str | None:
    """A whole cell as the rules for its kind and level show it."""
    how = rules.rule(kind, level).output
    return {"token": token, "mask": rules.mask(kind, value), "remove": None}[how]


def _shown(finding: Finding, text: str, book: TokenBook, rules: RedactionRules, level) -> str:
    """What one finding becomes in the output: a token, a mask or nothing, as the rules say."""
    value = text[finding.start : finding.end]
    how = rules.rule(finding.kind, level).output
    if how == "token":
        return book.token_for(finding.kind, value)
    return rules.mask(finding.kind, value) if how == "mask" else ""
