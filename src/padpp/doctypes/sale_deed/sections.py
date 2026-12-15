"""Splits a deed into its parts, so that each field is looked for only where it can be, and so
that an LLM asked about one missing field sees only that field's part.

A part is a (start, end) pair of positions in the document's text. The parts may overlap: the
price sits inside the recitals, and also has a part of its own. A part that is not found is
empty, (n, n), where n is the length of the text.

Page footers ("Sheet 2", "Sub Registrar Office ...", "Page 3") are printed on every page, so a
line that is repeated on two or more pages is blanked first, with spaces, so that every position
is still true. Without that a name or an address split over two pages would have a footer in the
middle of it.
"""

import re
from collections import Counter

from padpp.doctypes.sale_deed.wording import MONEY, any_of, labels, plain
from padpp.languages import Language, get_language
from padpp.models import RawDocument

SECTIONS = ("header", "parties", "recitals", "consideration", "schedule", "witnesses")
# A line this short, or shorter, is never taken for a footer: "VENDOR", "a.".
MIN_FOOTER = 4
# How far after the price's label its figure may stand, and how far its words may run.
AMOUNT_REACH = 80
WORDS_REACH = 400


def readable_text(doc: RawDocument) -> str:
    """The text of the document, as long as `doc.text`, with the repeated footer lines blanked."""
    if doc.table is not None:
        return doc.text
    pages = [page.text for page in doc.pages if page.text]
    if len(pages) < 2:
        return "\n\n".join(pages)
    on_pages = Counter(
        key for page in pages for key in {_key(line) for line in page.split("\n")} if key
    )
    repeated = {key for key, pages_with in on_pages.items() if pages_with >= 2}
    kept = [
        "\n".join(" " * len(line) if _key(line) in repeated else line for line in page.split("\n"))
        for page in pages
    ]
    return "\n\n".join(kept)


def _key(line: str) -> str:
    """What a line says with its digits made one sign: "Sheet 1" and "Sheet 2" are one footer."""
    squeezed = " ".join(line.casefold().split())
    return re.sub(r"\d+", "#", squeezed) if len(squeezed) >= MIN_FOOTER else ""


def split_sections(
    doc: RawDocument, language: Language | None = None
) -> dict[str, tuple[int, int]]:
    """The six parts of a deed, as positions in `readable_text(doc)` (the same as in `doc.text`).

    header: the registration stamp, above the title. parties: from the title to the first
    recital. recitals: from there to the schedule. consideration: the sentence with the price.
    schedule: the property and its boundaries. witnesses: from their heading to the end.
    """
    language = language or get_language("en")
    text = readable_text(doc)
    end = len(text)
    lines = _lines(text)

    def first(words: list[str], after: int = 0, whole: bool = True) -> int | None:
        """The index of the first line, from `after`, that is one of the words (or starts with
        one, when `whole` is False)."""
        wanted = [plain(word) for word in words]
        for index in range(after, len(lines)):
            said = lines[index][2]
            if any(said == w or (not whole and said.startswith(w + " ")) for w in wanted):
                return index
        return None

    title = first(labels(language, "title"))
    start = title + 1 if title is not None else 0
    recital = first(labels(language, "recital"), start, whole=False)
    schedule = _schedule(lines, labels(language, "schedule_heading"), start)
    after = max(start, schedule if schedule is not None else 0)
    witnesses = first(labels(language, "witness_heading"), after)
    execution = first(labels(language, "execution_clause"), after, whole=False)
    price = _price(text, language)

    def at(index: int | None) -> int | None:
        return None if index is None else lines[index][0]

    stops = [x for x in (at(recital), price[0] if price else None, at(schedule)) if x is not None]
    parties_end = min(stops, default=end)
    schedule_end = min((x for x in (at(execution), at(witnesses)) if x is not None), default=end)
    found = {
        "header": (0, at(title) if title is not None else 0),
        "parties": (lines[start][0] if start < len(lines) else end, parties_end),
        "recitals": (at(recital), at(schedule) if schedule is not None else end),
        "consideration": price,
        "schedule": (at(schedule), schedule_end),
        "witnesses": (at(witnesses), end),
    }
    return {name: _span(found[name], end) for name in SECTIONS}


def _span(span: tuple[int | None, int | None] | None, end: int) -> tuple[int, int]:
    if span is None or span[0] is None or span[1] is None or span[1] < span[0]:
        return (end, end)
    return (span[0], span[1])


def _lines(text: str) -> list[tuple[int, int, str]]:
    """Each line as (start, end, what it says in plain words)."""
    found, at = [], 0
    for line in text.split("\n"):
        found.append((at, at + len(line), plain(line)))
        at += len(line) + 1
    return found


def _schedule(lines: list[tuple[int, int, str]], headings: list[str], after: int) -> int | None:
    """The first line that is a heading of the schedule: the words alone, or the words and one
    letter or number ("SCHEDULE A"). A sentence that only begins with "Schedule" is not one."""
    pattern = re.compile("|".join(re.escape(plain(heading)) for heading in headings) or "(?!)")
    for index in range(after, len(lines)):
        said = lines[index][2]
        found = pattern.match(said)
        if found and re.fullmatch(r"(?: \w)?", said[found.end() :]):
            return index
    return None


def _price(text: str, language: Language) -> tuple[int, int] | None:
    """The line the price's label is on, to the line where its words end: the label, then a sum
    within reach, then the closing bracket of the words."""
    for label in any_of(labels(language, "consideration")).finditer(text):
        figure = MONEY.search(text, label.end(), label.end() + AMOUNT_REACH)
        if figure is None:
            continue
        begin = text.rfind("\n", 0, label.start()) + 1
        close = text.find(")", figure.end(), figure.end() + WORDS_REACH)
        stop = close if close != -1 else figure.end()
        line_end = text.find("\n", stop)
        return begin, len(text) if line_end == -1 else line_end
    return None
