"""Board files: config/boards/<name>.yaml, one per electricity board.

A file says how to recognise the board, what it is called, which labels only it uses, and
which charges it never prints. Supporting a new board means adding one file and nothing else.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

# Besides the bill's fields, a board may give labels for these two, which are not fields.
_PERIOD = "billing_period"  # both dates of the period in one cell
_KNOWN_KEYS = {
    "board_name",
    "state",
    "recognise",
    "labels",
    "not_charged",
    "sums",
    "name_and_address",
    "max_address_lines",
}


@dataclass(frozen=True)
class Board:
    name: str
    board_name: str
    state: str
    recognise: tuple[str, ...]
    labels: dict[str, tuple[str, ...]] = field(default_factory=dict)
    not_charged: frozenset[str] = frozenset()
    # A field that is the sum of several lines: other_charges = surcharge + fuel adjustment.
    sums: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # A label with the name on the line below it and the address on the lines after that.
    name_and_address: tuple[str, ...] = ()
    # An address longer than this is cut here and flagged. None means the handler's default.
    max_address_lines: int | None = None


def load_boards(folder: Path | None, field_names: set[str]) -> list[Board]:
    """Every board in the folder. A wrong file raises ValueError naming the file, never its text."""
    if folder is None or not folder.is_dir():
        return []
    boards = []
    for path in sorted(folder.glob("*.yaml")):
        try:
            boards.append(_read(path, field_names | {_PERIOD}))
        except (
            yaml.YAMLError,
            UnicodeDecodeError,
            TypeError,
            ValueError,
            AttributeError,
            KeyError,
        ):
            raise ValueError(f"board file {_safe(path.stem)} is not valid") from None
    return boards


def _safe(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "?", stem)


def _read(path: Path, names: set[str]) -> Board:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not set(data) <= _KNOWN_KEYS:
        raise ValueError
    labels = {k: _strings(v) for k, v in (data.get("labels") or {}).items()}
    sums = {k: _strings(v) for k, v in (data.get("sums") or {}).items()}
    not_charged = frozenset(_strings(data.get("not_charged") or []))
    if not (set(labels) <= names and set(sums) <= names and not_charged <= names):
        raise ValueError
    board_name, state = data["board_name"], data["state"]
    if not (isinstance(board_name, str) and isinstance(state, str) and board_name and state):
        raise ValueError
    recognise = _strings(data["recognise"])
    if not recognise:
        raise ValueError
    return Board(
        path.stem,
        board_name,
        state,
        recognise,
        labels,
        not_charged,
        sums,
        _strings(data.get("name_and_address") or []),
        _lines(data.get("max_address_lines")),
    )


def _strings(value) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError
    return tuple(value)


def _lines(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 20:
        raise ValueError
    return value
