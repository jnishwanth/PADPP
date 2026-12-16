"""How a result is scored against its fake document's correct answers (synthetic.common.Truth).

Three scores, each used by evaluation/run.py:

- `field_scores`: for each field, right or wrong. The same comparison as the acceptance tests
  (tests/helpers.py), so the report and the tests cannot disagree about what "right" means.
- `pii_scores`: how well the service found personal data, by kind. Precision is the share of
  what it hid that was really personal. Recall is the share of the real personal values it hid.
- `leak_rate`: the share of real personal values that can still be read in a text, by the same
  rule the no-leak test (LEAK-1) uses.
"""

import re
from dataclasses import dataclass

from synthetic.common import Truth
from tests.helpers import as_json, flat_fields, leaked_values

# A hidden piece shorter than this, in letters and digits, proves nothing when it sits inside a
# longer true value: "Ram" is in "Ramesh".
MIN_PART = 4


@dataclass(frozen=True)
class PrecisionRecall:
    found: int  # values hidden, of this kind
    right: int  # of those, the ones that are some real personal value (or a long part of one)
    true: int  # real personal values of this kind in the document
    caught: int  # of those, the ones some hidden value covers

    @property
    def precision(self) -> float | None:
        return self.right / self.found if self.found else None

    @property
    def recall(self) -> float | None:
        return self.caught / self.true if self.true else None

    def __add__(self, other: "PrecisionRecall") -> "PrecisionRecall":
        return PrecisionRecall(
            self.found + other.found,
            self.right + other.right,
            self.true + other.true,
            self.caught + other.caught,
        )


# Fields the generator writes no truth for (a notice's summary is `null`): whatever the service
# returns, there is nothing to compare it with, so it is not scored. PUB-1 checks it is there.
_NO_TRUTH_NO_SCORE = {"summary"}


def field_scores(body: dict, truth: Truth) -> dict[str, bool]:
    """Each field that is printed or returned, and whether it is right. `body` is the result as
    a privileged user sees it (real values put back). A field rightly empty is not scored, and
    nor is a summary the truth has none for."""
    got = {name: field["value"] for name, field in flat_fields(body).items()}
    want = {name: as_json(name, value) for name, value in truth.fields.items()}
    if isinstance(got.get("columns"), list) and isinstance(want.get("columns"), dict):
        # A spreadsheet: its columns are scored by name and kind, in order. Its rows are not:
        # their personal cells are blank by design, and the truth does not list them.
        got["columns"] = {c.get("name"): c.get("kind") for c in got["columns"]}
        got.pop("rows", None)
    # A named field the truth does not list at all (a truth file made by someone else may list
    # only the brief's fields) is not scored. A numbered entry (a third seller) always is.
    names = {n for n, v in got.items() if v is not None and (n in want or _numbered(n))}
    names |= {n for n, v in want.items() if v is not None}
    names -= {n for n in _NO_TRUTH_NO_SCORE if want.get(n) is None}
    return {name: _same(got.get(name), want.get(name), name) for name in sorted(names)}


def _numbered(name: str) -> bool:
    return any(part.isdigit() for part in name.split("."))


def _same(got: object, want: object, name: str = "") -> bool:
    if isinstance(got, dict) and isinstance(want, dict):
        return list(got.items()) == list(want.items())  # the order of columns matters too
    if name.endswith("address") and isinstance(got, str) and isinstance(want, str):
        # One comma-separated line that wraps, or one part per line: the same address when its
        # letters and digits are the same, in the same order.
        return _plain(got) == _plain(want)
    return type(got) is type(want) and got == want


def pii_scores(hidden: list[tuple[str, str]], truth: Truth) -> dict[str, PrecisionRecall]:
    """`hidden` is each (kind, original value) the service hid. A hidden value is right when
    it is a real personal value, or a part of one of at least four letters and digits, or holds
    one: an address can be hidden in pieces, or with the PIN code inside it. Kinds are compared
    only for recall's grouping: a name hidden as an ADDRESS is still hidden."""
    real = [(str(kind), _plain(value)) for kind, value in truth.pii]
    shown = [(str(kind), _plain(value)) for kind, value in hidden]
    scores: dict[str, PrecisionRecall] = {}
    for kind, value in shown:
        right = any(_covers(value, true) for _, true in real)
        scores[kind] = scores.get(kind, _ZERO) + PrecisionRecall(1, int(right), 0, 0)
    for kind, value in real:
        caught = any(_covers(piece, value) for _, piece in shown)
        scores[kind] = scores.get(kind, _ZERO) + PrecisionRecall(0, 0, 1, int(caught))
    return scores


_ZERO = PrecisionRecall(0, 0, 0, 0)


def _plain(value: str) -> str:
    return re.sub(r"[\W_]+", "", value).casefold()


def _covers(piece: str, value: str) -> bool:
    if not piece or not value:
        return False
    if piece == value or value in piece:
        return True
    return len(piece) >= MIN_PART and piece in value


def leak_rate(text: str, truth: Truth) -> float:
    """The share of the document's real personal values that can be read in `text`."""
    if not truth.pii:
        return 0.0
    return len(leaked_values(text, truth)) / len(truth.pii)
