"""The rules for electricity bills.

Labels come from the language file (common ones) and from a board's file (its own). Nothing in
this file names a board or prints a label. The steps for one field are: find its label, read
the value beside or below it, and check it has the shape of that field.
"""

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from padpp.confidence import base_confidence
from padpp.doctypes.base import FieldSpec, Handler
from padpp.doctypes.blocks import Block, block_below, span_box
from padpp.doctypes.eb_bill.boards import Board, load_boards
from padpp.doctypes.eb_bill.checks import check_bill
from padpp.doctypes.labels import find_labelled, label_spans, span_confidence
from padpp.languages import Language, get_language
from padpp.models import DocType, Field, Issue, Kind, Page, RawDocument, Sensitivity, Source
from padpp.values.dates import parse_date

DEFAULT_CONFIG = Path(__file__).resolve().parents[4] / "config"
_PERIOD = "billing_period"
_ANY_LETTER = r".*[^\W\d_].*"
# What a name line looks like when the name stands alone under a label: no digit, no comma.
_NAME = re.compile(r"[^\d,]*[^\W\d_][^\d,]*")

# Words that name a tariff class on Indian bills: low or high tension, and the kind of supply.
_TARIFF_WORDS = (
    "lt|ht|lmv|hmv|eht|ehv|domestic|residential|commercial|industrial|agricultural|agriculture|bulk"
)
TARIFF_SHAPE = (
    rf"(?i)(?=.*(?:\d|\b(?:{_TARIFF_WORDS})\b))"
    r"[A-Za-z0-9][\w\-/().,&]*(?: [\w\-/().,&]+){0,5}"
)

FIELDS = (
    FieldSpec("board_name", "text", required=False),
    FieldSpec("state", "text", required=False),
    FieldSpec("consumer_number", "text", kind=Kind.CONSUMER_NO, shape=r"(?=(?:\D*\d){4})[\w\-/ ]+"),
    FieldSpec("consumer_name", "text", kind=Kind.PERSON, shape=r"\D*[^\W\d_]\D*", loose=True),
    FieldSpec("service_address", "text", kind=Kind.ADDRESS, shape=_ANY_LETTER),
    FieldSpec("billing_period_start", "date"),
    FieldSpec("billing_period_end", "date"),
    FieldSpec("bill_date", "date"),
    FieldSpec("due_date", "date"),
    FieldSpec("units_consumed", "int"),
    FieldSpec("previous_reading", "int"),
    FieldSpec("current_reading", "int"),
    # A code ("LT-1", "LA1A") or words ("LT I Residential", "Domestic (Rural)"), up to six of them.
    # It must carry a digit or a word of the tariff vocabulary, so a neighbouring heading such as
    # "Sanctioned load" is never taken for it.
    FieldSpec("tariff_category", "text", shape=TARIFF_SHAPE),
    FieldSpec("fixed_charges", "amount"),
    FieldSpec("energy_charges", "amount"),
    FieldSpec("taxes", "amount"),
    FieldSpec("other_charges", "amount", required=False),
    FieldSpec("subsidy", "amount", required=False),
    FieldSpec("arrears", "amount", required=False),
    FieldSpec("total_amount", "amount"),
)
# A wrapped address is at most this many lines, unless the board's file says otherwise. A longer
# block has probably run into something else, so it is cut here and flagged.
MAX_ADDRESS_LINES = 4
# A row of at most this many words with another cell beside it, and no comma or PIN code, is a
# label and its value, not a line of an address.
SHORT_ROW = 3
_PIN = re.compile(r"\b\d{6}\b")
# A PIN code: six digits standing alone, the first not 0. An address ends on the line that has one.
_PIN_CODE = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
# How far to trust a value a rule is unsure of: below ASK_LLM (0.6), so the field is a gap.
DOUBTFUL = 0.5
# How far to trust a value that may be only part of what is printed. Below REVIEW (0.75), so a
# person is asked to look, and above ASK_LLM (0.6), because an LLM would see only the same text.
UNVERIFIED = 0.7
_SPECS = {spec.name: spec for spec in FIELDS}


@dataclass(frozen=True)
class _Found:
    value: object
    confidence: float
    scan: bool
    # True when the value may be only part of what is printed: a wrapped address read from a
    # page that has no word boxes cannot be joined, so only its first line is here.
    unverified: bool = False
    # True when a rule is unsure of the value (a block cut short by a label, say). The value is
    # kept, but below ASK_LLM and flagged, so an LLM is asked and a person sees it.
    doubtful: bool = False


class EbBill(Handler):
    # Optional to the rules, but asked of an LLM when a bill from an unknown board does not name
    # them in a way the rules can read.
    asked_when_missing = frozenset({"board_name", "state"})

    doc_type = DocType.EB_BILL
    base_sensitivity = Sensitivity.CONFIDENTIAL
    fields = FIELDS
    uses_llm = True

    def __init__(self, boards: Path | None = None, languages: Path | None = None):
        """`boards` and `languages` are the folders config/boards and config/languages. A folder
        that is not there raises ValueError: a service with no boards or no labels would read
        every bill as empty and say nothing."""
        if boards is None:
            boards = DEFAULT_CONFIG / "boards"
        if not boards.is_dir():
            raise ValueError("the boards folder is missing")
        self.boards = load_boards(boards, set(_SPECS))
        self._languages = languages
        try:
            english = self._language("en")
        except KeyError:
            raise ValueError("the language file is missing") from None
        if not english.labels.get("eb_bill"):
            raise ValueError("the language file has no bill labels")
        self._by_name = {board.board_name: board for board in self.boards}
        self.keywords = dict(english.keywords.get("eb_bill", {}))
        self._board_labels = tuple(
            _words_of(label)
            for board in self.boards
            for labels in (*board.labels.values(), *board.sums.values(), board.name_and_address)
            for label in labels
        )
        self._board_headings = frozenset(
            _plain_text(label)
            for board in self.boards
            for labels in (*board.labels.values(), *board.sums.values(), board.name_and_address)
            for label in labels
        )

    @classmethod
    def from_config(cls, config: Path) -> "EbBill":
        """The handler for a config folder, with boards/ and languages/ inside it."""
        return cls(config / "boards", config / "languages")

    def for_config(self, config: Path) -> "EbBill":
        """What `handlers_for` calls: this type, made to read that folder."""
        return self.from_config(config)

    @classmethod
    def unloaded(cls) -> "EbBill":
        """A handler that has read no file. It reads the config that comes with the code the
        first time anything needs it (the keywords, the boards), which only tools and tests do:
        the service uses `for_config`. This lets the package list its types at import time
        without opening a file, so a copy of the code with no config beside it can still be
        imported."""
        handler = cls.__new__(cls)
        handler.__dict__["_unloaded"] = True
        return handler

    def __getattr__(self, name: str):
        # Reached only for an attribute that is not set, so a handler made by `unloaded` reads
        # its config on first use. Anything else is an ordinary missing attribute.
        if not name.startswith("__") and self.__dict__.pop("_unloaded", False):
            self.__init__()
            return getattr(self, name)
        raise AttributeError(name)

    def _language(self, code: str) -> Language:
        """The words of a language, from this handler's folder. An unknown code gives English."""
        try:
            return get_language(code, self._languages)
        except KeyError:
            return get_language("en", self._languages)

    # ---- extract ----

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        pages = [page for page in doc.pages if page.text]
        board, board_found = self._recognise(pages)
        never = board.not_charged if board else frozenset()
        found: dict[str, _Found | None] = {}
        for spec in FIELDS:
            if spec.name in never:
                found[spec.name] = None
            elif spec.name == "board_name":
                found[spec.name] = board_found and _Found(board.board_name, *board_found[1:])
            elif spec.name == "state":
                found[spec.name] = board_found and _Found(board.state, *board_found[1:])
            elif spec.name in ("consumer_name", "service_address"):
                found[spec.name] = None  # filled below, as the two may share a block
            elif spec.name in ("billing_period_start", "billing_period_end"):
                found[spec.name] = self._period(pages, spec, board)
            else:
                found[spec.name] = self._plain(pages, spec, board)
        if "consumer_name" not in never:
            found["consumer_name"] = self._name(pages, board)
        if "service_address" not in never:
            found["service_address"] = self._address(pages, board)
        if board is None and pages:
            # No board file: the bill's own header may still name the board and its state.
            found["board_name"] = _printed_board(pages[0])
            address = found["service_address"]
            states = self._language(pages[0].language).states
            found["state"] = _printed_state(pages[0], states, address and str(address.value))
        return {spec.name: _field(spec, found[spec.name]) for spec in FIELDS}

    def not_charged(self, fields: dict[str, Field]) -> frozenset[str]:
        """The charges the recognised board never prints."""
        name = fields.get("board_name")
        board = self._by_name.get(name.value) if name and isinstance(name.value, str) else None
        return board.not_charged if board else frozenset()

    def check(self, fields: dict[str, Field]) -> list[Issue]:
        return check_bill(fields)

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        """A bill is one page or two, so the LLM is shown all of it."""
        return [(0, len(doc.text))] if doc.text else []

    # ---- finding the board ----

    def _recognise(
        self, pages: list[Page]
    ) -> tuple[Board | None, tuple[Board, float, bool] | None]:
        best: tuple[int, Board, float, bool] | None = None
        for board in self.boards:
            count, confidence, scan = 0, 1.0, False
            for phrase in board.recognise:
                pattern = re.compile(r"\s+".join(map(re.escape, phrase.split())), re.IGNORECASE)
                for page in pages:
                    if found := pattern.search(page.text):
                        count += 1
                        confidence = min(confidence, span_confidence(page, *found.span()))
                        scan = scan or page.is_scan
                        break
            if count and (best is None or count > best[0]):
                best = (count, board, confidence, scan)
        if best is None:
            return None, None
        return best[1], (best[1], best[2], best[3])

    # ---- reading fields ----

    def _labels(self, name: str, board: Board | None, language: Language) -> list[str]:
        own = list(board.labels.get(name, ())) if board else []
        common = list(language.labels.get("eb_bill", {}).get(name, ()))
        return [*sorted(own, key=len, reverse=True), *sorted(common, key=len, reverse=True)]

    def _headings(self, language: Language) -> frozenset[str]:
        """Every label of every field, board's and common. A cell that is one of them is a
        heading, so it is never the value of a neighbouring label."""
        common = language.labels.get("eb_bill", {}).values()
        return self._board_headings | {_plain_text(label) for labels in common for label in labels}

    def _starts_label(self, page: Page):
        """A test of whether some text begins with a label, as a label and not as a word of
        something longer. "Tariff: LT-1", "Tariff   LT-1", "Tariff LT-1" and "Tariff Due Date"
        begin with the label Tariff. "Tariff Road" and "Tax Colony, Phase 2" do not."""
        common = self._language(page.language).labels.get("eb_bill", {}).values()
        known = {*self._board_labels, *(_words_of(l) for ls in common for l in ls)}
        known.discard(())

        def starts(text: str, colon_only: bool = False) -> bool:
            found = list(re.finditer(r"[^\W_]+", text.casefold()))
            words = tuple(m[0] for m in found)
            for label in known:
                n = len(label)
                if words[:n] != label:
                    continue
                after = text[found[n - 1].end() :].lstrip(".")
                following = after.split()
                if colon_only:
                    if after.lstrip(" ").startswith(":"):
                        return True
                    continue
                if (
                    not following
                    or after.lstrip(" ").startswith(":")
                    or after.startswith("  ")
                    or any(c.isdigit() for c in following[0])
                    or any(words[n : n + len(k)] == k for k in known)
                ):
                    return True
            return False

        return starts

    def _foreign(self, page: Page):
        """Whether a line under an address is a different kind of line. An address line has a
        comma or a PIN code. One that has neither is another kind if it is a short label with
        something beside it, or contains a word like "meter" or "voltage". (A line much shorter
        than the one above is not taken for another kind: "Tariff Road" can be a last line.)"""
        block_words = self._language(page.language).block_words

        def foreign(text: str, others_follow: bool) -> bool:
            if "," in text or _PIN.search(text):
                return False
            words = text.split()
            if any(w.casefold().strip(".:") in block_words for w in words):
                return True
            return len(words) <= SHORT_ROW and others_follow

        return foreign

    def _heading_test(self, page: Page):
        """Whether a cell is a heading: a label alone, or a label and a colon ("Due Date: ..."),
        as in a list of "Label: value" lines."""
        headings = self._headings(self._language(page.language))
        starts = self._starts_label(page)
        return lambda raw: _plain_text(raw) in headings or starts(raw, colon_only=True)

    def _accepts(self, read, page: Page):
        """The test find_labelled uses to decide whether a cell can be the value."""
        code = _code(page.language)
        headings = self._headings(self._language(page.language))
        return lambda raw: _plain_text(raw) not in headings and read(raw, code) is not None

    def _plain(self, pages: list[Page], spec: FieldSpec, board: Board | None) -> _Found | None:
        if board and spec.name in board.sums:
            return self._sum(pages, spec, board)
        for page in pages:
            language = self._language(page.language)
            hit = self._hit(page, spec, self._labels(spec.name, board, language))
            if hit:
                return _Found(*hit[:2], page.is_scan, doubtful=hit[2].doubtful)
        return None

    def _hit(self, page: Page, spec: FieldSpec, labels: list[str]):
        lang = _code(page.language)
        hit = find_labelled(
            page,
            labels,
            self._accepts(spec.read, page),
            last_in_run=spec.value_type == "amount",
            language=self._language(page.language),
            is_heading=self._heading_test(page) if spec.loose else None,
        )
        if hit is None:
            return None
        value = spec.read(hit.raw, lang)
        if hit.deducted and isinstance(value, Decimal) and value != 0:
            value = -abs(value)  # "Less: Govt subsidy 1,040.00" is taken off
        return value, hit.confidence, hit

    def _sum(self, pages: list[Page], spec: FieldSpec, board: Board) -> _Found | None:
        parts = []
        for label in board.sums[spec.name]:
            part = None
            for page in pages:
                if hit := self._hit(page, spec, [label]):
                    part = (hit[0], hit[1], page.is_scan, hit[2].doubtful)
                    break
            if part is None:
                return None  # half a sum is a wrong number, so it is no number
            parts.append(part)
        return _Found(
            sum((p[0] for p in parts), Decimal(0)),
            min(p[1] for p in parts),
            any(p[2] for p in parts),
            doubtful=any(p[3] for p in parts),
        )

    def _period(self, pages: list[Page], spec: FieldSpec, board: Board | None) -> _Found | None:
        own = self._plain(pages, spec, board)
        if own:
            return own
        wanted = 0 if spec.name.endswith("start") else 1
        for page in pages:
            language = self._language(page.language)
            dates = _DateRange(language, _code(page.language))
            hit = find_labelled(
                page,
                self._labels(_PERIOD, board, language),
                self._accepts(dates.read, page),
                language=language,
            )
            if hit:
                return _Found(dates.read(hit.raw)[wanted], hit.confidence, page.is_scan)
        return None

    def _name(self, pages: list[Page], board: Board | None) -> _Found | None:
        spec = _SPECS["consumer_name"]
        if board and (stacked := self._stacked(pages, board)):
            name, _address = stacked
            return name
        return self._plain(pages, spec, board)

    def _address(self, pages: list[Page], board: Board | None) -> _Found | None:
        spec = _SPECS["service_address"]
        if board and (stacked := self._stacked(pages, board)) and stacked[1]:
            return stacked[1]
        for page in pages:
            language = self._language(page.language)
            hit = find_labelled(
                page,
                self._labels(spec.name, board, language),
                self._accepts(spec.read, page),
                language=language,
            )
            if hit is None:
                continue
            first = (hit.start, hit.end)
            box = span_box(page, *first)
            label_box = span_box(page, hit.label_start, hit.label_end)
            same_line = page.text.count("\n", 0, hit.start) == page.text.count(
                "\n", 0, hit.label_end
            )
            column = label_box[0] if label_box and same_line else None
            starts = self._starts_label(page)
            raw, cut = _cut_at_label(hit.raw, starts)
            block = (
                Block([])
                if cut or not box or _has_pin(raw)
                else block_below(
                    page,
                    *first,
                    column_from=column,
                    stop=starts,
                    foreign=self._foreign(page),
                    last_line=_has_pin,
                )
            )
            limit = (board.max_address_lines if board else None) or MAX_ADDRESS_LINES
            more = block.segments[: limit - 1]
            joined = _joined(
                [raw, *(s.text for s in more)],
                [hit.confidence, *(s.confidence for s in more)],
                page,
            )
            long = len(block.segments) > len(more)
            return replace(joined, unverified=box is None, doubtful=cut or block.shortened or long)
        return None

    def _stacked(self, pages: list[Page], board: Board):
        """The name on the line below a label, and the address on the lines after it.

        The first line is the name only if it looks like one: no digits and no comma. If the
        bill has no name line, that line is the address, and the name is left empty.
        """
        for page in pages:
            starts = self._starts_label(page)
            for label in board.name_and_address:
                for start, end, _ in label_spans(page, label, self._language(page.language)):
                    block = block_below(
                        page,
                        start,
                        end,
                        left_only=True,
                        stop=starts,
                        foreign=self._foreign(page),
                        check_from=1,
                        last_line=_has_pin,
                    )
                    lines = block.segments
                    if not lines:
                        continue
                    first = lines[0].text
                    named = _NAME.fullmatch(first) is not None
                    name = _joined([first], [lines[0].confidence], page) if named else None
                    rest = lines[1:] if named else lines
                    limit = board.max_address_lines or MAX_ADDRESS_LINES
                    long = len(rest) > limit
                    rest = rest[:limit]
                    address = (
                        replace(
                            _joined([s.text for s in rest], [s.confidence for s in rest], page),
                            doubtful=block.shortened or long,
                        )
                        if rest
                        else None
                    )
                    return name, address
        return None


class _DateRange:
    """Two dates in one cell, as in "17-05-2026 - 17-06-2026" or "17 May to 17 June 2026"."""

    def __init__(self, language: Language, code: str = "en"):
        words = "|".join(re.escape(w) for w in sorted(language.range_words, key=len, reverse=True))
        self._split = re.compile(
            rf"\s+(?:[-–—]|{words})\s+" if words else r"\s+[-–—]\s+", re.IGNORECASE
        )
        self._code = code

    # OCR often drops the spaces round a dash: "17-07-2026-17-09-2026". A year of four digits
    # then ends the first date, and a digit starts the second.
    _TIGHT = re.compile(r"(\S*\d{4})\s*[-–—]\s*(\d\S*)")

    def read(self, raw: str, _code: str = ""):
        raw = raw.strip()
        parts = self._split.split(raw)
        if len(parts) != 2 and (tight := self._TIGHT.fullmatch(raw)):
            parts = list(tight.groups())
        if len(parts) != 2:
            return None
        start, end = parse_date(parts[0], self._code), parse_date(parts[1], self._code)
        return (start, end) if start and end else None


# The letterhead: where a board prints its name, its short name and its state.
HEADER_LINES = 6
# A short name in brackets, as boards print it after their full name: "(MSEDCL)", "( KSEB )".
_BRACKETED = re.compile(r"\(\s*([A-Z][A-Z-]{2,9})\s*\)")


def _printed_board(page: Page) -> _Found | None:
    """The short name in brackets in the letterhead, when its letters are, in order, initials of
    the words before it on its line or the line above: "Maharashtra State Electricity
    Distribution Co. Ltd. (MSEDCL)". The initials keep out words such as "(ORIGINAL)"."""
    lines = page.text.split("\n")
    offset = 0
    for number, line in enumerate(lines[:HEADER_LINES]):
        for match in _BRACKETED.finditer(line):
            before = (lines[number - 1] if number else "") + " " + line[: match.start()]
            initials = iter(word[0].casefold() for word in re.findall(r"[A-Za-z]\S*", before))
            short = match[1].replace("-", "").casefold()
            if all(any(letter == first for first in initials) for letter in short):
                start, end = offset + match.start(1), offset + match.end(1)
                return _Found(match[1], span_confidence(page, start, end), page.is_scan)
        offset += len(line) + 1
    return None


def _printed_state(page: Page, states: frozenset[str], address: str | None) -> _Found | None:
    """The first state or union territory named in the service address, or else in the
    letterhead. The address comes first: the supply is there, and a letterhead may give a head
    office in another state. The list of states is fixed, so a new board needs no new words."""
    header = "\n".join(page.text.split("\n")[:HEADER_LINES])
    # Longest first, so that "West Bengal" is found as itself.
    names = sorted(states, key=len, reverse=True)
    for where, text in (("address", address or ""), ("header", header)):
        hits = [
            (found.start(), -len(name), name, found)
            for name in names
            if (found := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE))
        ]
        if hits:
            _, _, name, found = min(hits)
            confidence = span_confidence(page, *found.span()) if where == "header" else 1.0
            return _Found(_title(name), confidence, page.is_scan)
    return None


def _title(state: str) -> str:
    """The language file keeps names in lower case: "jammu and kashmir" -> "Jammu and Kashmir"."""
    return " ".join(w if w in ("and", "of") else w.capitalize() for w in state.split())


def _words_of(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", text.casefold()))


def _plain_text(text: str) -> str:
    """Letters and digits only, in lower case, so that "Bill Date:" and "BILL DATE" are one."""
    return re.sub(r"[\W_]+", "", text.casefold())


def _has_pin(text: str) -> bool:
    return _PIN_CODE.search(text) is not None


def _cut_at_label(text: str, starts) -> tuple[str, bool]:
    """The text up to the first word that begins a label, and whether it was cut."""
    words = text.split(" ")
    for i in range(1, len(words)):
        if starts(" ".join(words[i:])):
            return " ".join(words[:i]), True
    return text, False


def _joined(texts: list[str], confidences: list[float], page: Page) -> _Found:
    return _Found(" ".join(" ".join(texts).split()), min(confidences), page.is_scan)


def _field(spec: FieldSpec, found: _Found | None) -> Field:
    if found is None or found.value is None:
        return Field(None, 0.0, Source.deterministic, spec.kind)
    source = Source.ocr_rule if found.scan else Source.deterministic
    confidence = base_confidence(source, found.confidence)
    if found.doubtful:
        return Field(found.value, min(confidence, DOUBTFUL), source, spec.kind, needs_review=True)
    if found.unverified:
        return Field(found.value, min(confidence, UNVERIFIED), source, spec.kind, needs_review=True)
    return Field(found.value, confidence, source, spec.kind)


def _code(code: str) -> str:
    try:
        get_language(code)
        return code
    except KeyError:
        return "en"
