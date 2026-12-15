"""The people of a deed: sellers, buyers and witnesses.

A person is found by the word that says whose child or wife they are ("S/o"), because every
deed has it and a name alone has no shape. The name is read backwards from there, up to a title
or a word such as "BY", and the rest of the person's details are read from the text up to the
next person's name. The text is split into sellers and buyers at the line that says "in favour
of". Any number of people is fine, and a person may be split over two pages.
"""

import re
from dataclasses import dataclass, field

from padpp.doctypes.sale_deed.wording import any_of, flex, labels, squeeze
from padpp.languages import Language, get_language
from padpp.models import Kind
from padpp.values.ids import find_ids

# The kind of each detail of a person. Age and relation say nothing that finds someone.
PARTY_KINDS = {
    "name": Kind.PERSON,
    "relation": None,
    "relative_name": Kind.PERSON,
    "age": None,
    "address": Kind.ADDRESS,
    "aadhaar": Kind.AADHAAR,
    "pan": Kind.PAN,
}
AADHAAR_DIGITS = 12
_NAME_WORD = re.compile(r"[^\W\d_][\w.'’\-]*")
# A name is at most this many words, so a missing title cannot pull a whole sentence in.
MAX_NAME_WORDS = 6
_GLUED_TITLE = re.compile(r"([^\W\d_]+)\.(?=[^\W\d_])")
_PIN = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
_NUMBERED = re.compile(r"^[ \t]*\d+[.)][ \t]+(\S.*)$", re.MULTILINE)


@dataclass(frozen=True)
class Party:
    name: str | None
    relation: str | None
    relative_name: str | None
    age: int | None
    address: str | None
    aadhaar: str | None
    pan: str | None
    # Where each detail stands in the text parsed, as (start, end), for the reader's confidence.
    spans: dict[str, tuple[int, int]] = field(default_factory=dict, compare=False, repr=False)


def parse_parties(text: str, language: Language | None = None) -> tuple[list[Party], list[Party]]:
    """The sellers and the buyers in the text, in the order they are printed. With no line that
    says "in favour of", everyone is a seller."""
    language = language or get_language("en")
    relations = _relations(language)
    markers = list(relations.finditer(text))
    divider = _divider(text, language, markers[0].end() if markers else 0)
    cut = divider[0] if divider else len(text)
    sellers = _people(text, 0, cut, markers, language)
    buyers = _people(text, divider[1], len(text), markers, language) if divider else []
    return sellers, buyers


def parse_witnesses(text: str, language: Language | None = None) -> list[tuple[str, int, int]]:
    """The names of the numbered lines of the witnesses, with where each stands in the text.
    Only the first line of each item is read: its name comes before any comma or relation."""
    language = language or get_language("en")
    relations = _relations(language)
    found = []
    for line in _NUMBERED.finditer(text):
        first = line.start(1)
        written = line[1]
        cut = min(
            [m.start() for m in (re.search(",", written), relations.search(written)) if m],
            default=len(written),
        )
        words = [m for m in re.finditer(r"\S+", written[:cut])]
        while words and _is_title(words[0][0], language):
            words.pop(0)
        if words and all(_NAME_WORD.fullmatch(w[0]) for w in words):
            found.append(
                (
                    squeeze(" ".join(w[0] for w in words)),
                    first + words[0].start(),
                    first + words[-1].end(),
                )
            )
    return found


def _relations(language: Language) -> re.Pattern:
    """Any of the words that say whose child or wife someone is."""
    words = [w for name in ("son", "daughter", "wife") for w in labels(language, name)]
    body = "|".join(flex(word) for word in words) or "(?!)"
    return re.compile(rf"(?<!\w)(?:{body})\.?(?=[\s,])", re.IGNORECASE)


def _canonical(found: str, language: Language) -> str:
    """How the result writes this relation: the first word of its list."""
    for name in ("son", "daughter", "wife"):
        options = labels(language, name)
        if any(re.fullmatch(flex(word) + r"\.?", found, re.IGNORECASE) for word in options):
            return _first(language, name)
    return found


def _first(language: Language, name: str) -> str:
    return language.labels["sale_deed"][name][0]


def _divider(text: str, language: Language, after: int) -> tuple[int, int] | None:
    """Where the line between sellers and buyers is: on a line of its own if there is one."""
    body = "|".join(flex(word) for word in labels(language, "buyer_divider"))
    if not body:
        return None
    alone = re.compile(rf"^[ \t]*(?:{body})[ \t]*:?[ \t]*$", re.IGNORECASE | re.MULTILINE)
    found = alone.search(text, after) or any_of(labels(language, "buyer_divider")).search(
        text, after
    )
    return (found.start(), found.end()) if found else None


def _is_title(word: str, language: Language) -> bool:
    return word.casefold().rstrip(".") in language.titles


def _name_before(text: str, floor: int, end: int, language: Language) -> tuple[int, int] | None:
    """The span of the name that ends at `end`, read backwards no further than `floor`."""
    before = text[floor:end].rstrip(" \t\r\n,")
    leads = {w.casefold() for w in labels(language, "name_lead")}
    taken = []
    for word in reversed(list(re.finditer(r"\S+", before))):
        said = word[0]
        glued = _GLUED_TITLE.match(said)
        if glued and _is_title(glued[1], language):
            # A reader dropped the space after the title: "Sri.Ningegowda".
            taken.append((word.start() + glued.end(), word.end()))
            break
        if (
            len(taken) == MAX_NAME_WORDS
            or _is_title(said, language)
            or said.casefold().rstrip(".") in leads
            or not _NAME_WORD.fullmatch(said)
        ):
            break
        taken.append((word.start(), word.end()))
    if not taken:
        return None
    return floor + taken[-1][0], floor + taken[0][1]


def _people(
    text: str, low: int, high: int, markers: list[re.Match], language: Language
) -> list[Party]:
    marks = [m for m in markers if low <= m.start() < high]
    names = []
    floor = low
    for mark in marks:
        names.append(_name_before(text, floor, mark.start(), language))
        floor = mark.end()
    starts = [(name[0] if name else mark.start()) for name, mark in zip(names, marks, strict=True)]
    ends = [*starts[1:], high][: len(starts)]
    return [
        _person(text, name, mark, start, end, language)
        for name, mark, start, end in zip(names, marks, starts, ends, strict=True)
    ]


def _person(
    text: str,
    name: tuple[int, int] | None,
    mark: re.Match,
    start: int,
    end: int,
    language: Language,
) -> Party:
    spans: dict[str, tuple[int, int]] = {}
    chunk = text[start:end]

    def put(label: str, a: int, b: int) -> None:
        spans[label] = (start + a, start + b)

    if name:
        spans["name"] = name
    spans["relation"] = (mark.start(), mark.end())
    relative = _relative(text, mark.end(), end, language)
    if relative:
        spans["relative_name"] = relative[1:]
    age = _age(chunk, language)
    if age:
        put("age", *age[1:])
    address = _address(chunk, language)
    if address:
        put("address", *address[1:])
    ids = {}
    for finding in find_ids(chunk, language):
        label = {"AADHAAR": "aadhaar", "PAN": "pan"}.get(str(finding.kind))
        if label and label not in ids:
            ids[label] = _written(label, chunk[finding.start : finding.end])
            put(label, finding.start, finding.end)
    return Party(
        name=squeeze(text[name[0] : name[1]]) if name else None,
        relation=_canonical(mark[0].rstrip("."), language),
        relative_name=relative[0] if relative else None,
        age=age[0] if age else None,
        address=address[0] if address else None,
        aadhaar=ids.get("aadhaar"),
        pan=ids.get("pan"),
        spans=spans,
    )


def _written(label: str, found: str) -> str:
    """An ID as printed. An Aadhaar whose spaces a reader dropped is put back in groups of four."""
    digits = re.sub(r"\D", "", found)
    if label == "aadhaar" and len(digits) == AADHAAR_DIGITS and re.fullmatch(r"[\d\s\-]+", found):
        return " ".join(digits[n : n + 4] for n in range(0, AADHAAR_DIGITS, 4))
    return squeeze(found)


def _relative(text: str, begin: int, end: int, language: Language) -> tuple[str, int, int] | None:
    """The name after the relation word: to the comma, or to the age if no comma comes first."""
    rest = text[begin:end]
    cut = min(
        [
            m.start()
            for m in (re.search(",", rest), any_of(labels(language, "age")).search(rest))
            if m
        ],
        default=len(rest),
    )
    words = list(re.finditer(r"\S+", rest[:cut]))
    while words and _is_title(words[0][0], language):
        words.pop(0)
    if not words or not all(_NAME_WORD.fullmatch(w[0]) for w in words):
        return None
    return squeeze(" ".join(w[0] for w in words)), begin + words[0].start(), begin + words[-1].end()


def _age(chunk: str, language: Language) -> tuple[int, int, int] | None:
    body = "|".join(flex(word) for word in labels(language, "age"))
    found = re.search(rf"(?<!\w)(?:{body})(?!\w)\W{{0,3}}(\d{{1,3}})(?!\d)", chunk, re.IGNORECASE)
    return (int(found[1]), found.start(1), found.end(1)) if found else None


def _address(chunk: str, language: Language) -> tuple[str, int, int] | None:
    """What follows "residing at", to its PIN code or, if none comes first, to the next word that
    begins something else ("holding PAN", "Aadhaar No."), or to the end of the person's text."""
    triggers = sorted(language.address_triggers, key=len, reverse=True)
    opening = any_of(triggers).search(chunk) if triggers else None
    if opening is None:
        return None
    stops = [
        *language.address_stops,
        *language.id_words.get("aadhaar", ()),
        *language.id_words.get("pan", ()),
    ]
    stop = (
        any_of(sorted(stops, key=len, reverse=True)).search(chunk, opening.end()) if stops else None
    )
    pin = _PIN.search(chunk, opening.end())
    if pin and (stop is None or pin.start() < stop.start()):
        last = pin.end()
    else:
        last = stop.start() if stop else len(chunk)
    written = chunk[opening.end() : last]
    stripped = written.strip(" \t\r\n,;.-")
    if not stripped:
        return None
    first = opening.end() + (len(written) - len(written.lstrip(" \t\r\n,;.-")))
    # "Pune- 411001" and "Pune -411001" are "Pune - 411001" as it is usually written.
    spaced = re.sub(r"\s*[-–]\s*(?=[1-9]\d{5}$)", " - ", squeeze(stripped))
    return spaced, first, first + len(stripped)
