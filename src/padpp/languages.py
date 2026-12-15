"""Reads one language file from config/languages/. All words that depend on a language live there."""

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

DEFAULT_FOLDER = Path(__file__).resolve().parents[2] / "config" / "languages"

# A language code such as en, ta or hi, and nothing that could point outside the folder.
_CODE = re.compile(r"[a-z]{2,3}(?:-[a-z]{2,4})?")


@dataclass(frozen=True)
class Language:
    number_words: dict[str, int]
    months: dict[str, int]
    labels: dict[str, dict[str, list[str]]]
    filler_words: frozenset[str] = frozenset()
    date_words: frozenset[str] = frozenset()
    ordinal_suffixes: frozenset[str] = frozenset()
    # Words that sit next to an ID and say what it is, by kind: {aadhaar: {...}, pincode: {...}}.
    id_words: dict[str, frozenset[str]] = field(default_factory=dict)
    # States and union territories. A PIN code often follows one: "Chennai, Tamil Nadu 600001".
    states: frozenset[str] = frozenset()
    # A word at the start of a line that means "take this off": "Less: Govt subsidy".
    deduction_words: frozenset[str] = frozenset()
    # Words between the two dates of a period: "17-05-2026 to 17-06-2026".
    range_words: frozenset[str] = frozenset()
    # Words after a number that say what it counts: "104 kWh". They are not part of the number.
    unit_words: frozenset[str] = frozenset()
    # Words that mark a row of a bill as something other than an address line: "Meter Readings
    # for Meter ID", "Supply Voltage 230V Single Phase".
    block_words: frozenset[str] = frozenset()
    # Words that mark a rate: "104 kWh at Rs 5.80 per unit". With the unit words they tell a
    # quantity and a rate from the amount at the end of a row.
    rate_words: frozenset[str] = frozenset()
    # Words that suggest a document type, with a weight each, by type: {eb_bill: {kwh: 2}}.
    keywords: dict[str, dict[str, int]] = field(default_factory=dict)
    # The context layer of personal-data detection (privacy/detectors/context.py).
    # Labels before an ID, by kind: {"CONSUMER_NO": {"consumer no"}}.
    number_labels: dict[str, frozenset[str]] = field(default_factory=dict)
    # Labels before a handle with an @ in it, by kind: {"CODE": {"upi id"}}.
    handle_labels: dict[str, frozenset[str]] = field(default_factory=dict)
    # Labels before the name of a place, by kind: {"PLACE": {"section"}}.
    place_labels: dict[str, frozenset[str]] = field(default_factory=dict)
    # Labels before a private amount: a deed's price, and the duty and fee that give it away.
    price_labels: frozenset[str] = frozenset()
    # Units of an area of land ("sq. ft.", "acres", "guntas"). A figure before one is an extent.
    area_units: frozenset[str] = frozenset()
    # The word before an amount written out ("Rupees") and the word after it ("Only").
    amount_words_start: frozenset[str] = frozenset()
    amount_words_end: frozenset[str] = frozenset()
    # Words before a name ("S/o"), words before a name that must be alone on its line ("North by"),
    # and titles that are not part of a name ("Thiru").
    name_triggers: frozenset[str] = frozenset()
    name_alone_triggers: frozenset[str] = frozenset()
    titles: frozenset[str] = frozenset()
    # Words that are never a person's name here: roles ("vendor"), offices ("governor") and the
    # small words between them. A model's person made only of these is let go (privacy/not_names.py).
    not_name_words: frozenset[str] = frozenset()
    # Words that name a government office ("secretariat"). In a notice, a model's address that
    # holds one is the issuing office's, which is public (privacy/offices.py).
    office_words: frozenset[str] = frozenset()
    # How a law is cited by number and year: the word before it ("act"), the word for "number"
    # ("no") and the word between number and year ("of"). privacy/citations.py.
    citations: dict[str, frozenset[str]] = field(default_factory=dict)
    # Words before an address ("residing at"), and words that end one that has no PIN code.
    address_triggers: frozenset[str] = frozenset()
    address_stops: frozenset[str] = frozenset()
    # Words that begin an address that follows a person's name and a comma ("No.", "Flat").
    address_starts: frozenset[str] = frozenset()
    # Labels of an address in a box of its own ("Address"), whose later lines sit under its first.
    address_labels: frozenset[str] = frozenset()
    # Words in a spreadsheet heading that mark a personal column, by kind, in priority order.
    column_headings: dict[str, frozenset[str]] = field(default_factory=dict)
    # Phrases that read as an order to an AI ("ignore previous instructions"). The gateway
    # sends nothing from a text that holds one.
    injection_phrases: frozenset[str] = frozenset()


def available_languages(folder: Path | None = None) -> list[str]:
    """The codes of the language files in the folder, with `en` first."""
    found = {
        path.stem
        for path in (folder or DEFAULT_FOLDER).glob("*.yaml")
        if _CODE.fullmatch(path.stem)
    }
    return sorted(found, key=lambda code: (code != "en", code))


def get_language(code: str, folder: Path | None = None) -> Language:
    """The words of one language. An unknown code raises KeyError holding only the code."""
    if not isinstance(code, str) or not _CODE.fullmatch(code):
        raise KeyError(code)
    return _load(code, (folder or DEFAULT_FOLDER).resolve())


@cache
def _load(code: str, folder: Path) -> Language:
    path = folder / f"{code}.yaml"
    try:
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except FileNotFoundError:
        raise KeyError(code) from None
    except (yaml.YAMLError, UnicodeDecodeError):
        # The reader's own message can quote the text of the file. Say only which language.
        raise ValueError(f"language file {code} is not valid") from None
    try:
        return _build(data)
    except (TypeError, ValueError, AttributeError):
        raise ValueError(f"language file {code} is not valid") from None


def _build(data: dict) -> Language:
    return Language(
        number_words=_numbers(data.get("number_words")),
        months=_numbers(data.get("months")),
        labels=data.get("labels") or {},
        filler_words=_words(data.get("filler_words")),
        date_words=_words(data.get("date_words")),
        ordinal_suffixes=_words(data.get("ordinal_suffixes")),
        states=_words(data.get("states")),
        deduction_words=_words(data.get("deduction_words")),
        range_words=_words(data.get("range_words")),
        unit_words=_words(data.get("unit_words")),
        rate_words=_words(data.get("rate_words")),
        block_words=_words(data.get("block_words")),
        keywords={
            str(kind): _numbers(words) for kind, words in (data.get("keywords") or {}).items()
        },
        id_words={str(kind): _words(words) for kind, words in (data.get("id_words") or {}).items()},
        number_labels={
            str(kind): _words(words) for kind, words in (data.get("number_labels") or {}).items()
        },
        handle_labels={
            str(kind): _words(words) for kind, words in (data.get("handle_labels") or {}).items()
        },
        place_labels={
            str(kind): _words(words) for kind, words in (data.get("place_labels") or {}).items()
        },
        price_labels=_words(data.get("price_labels")),
        area_units=_words(data.get("area_units")),
        amount_words_start=_words(data.get("amount_words_start")),
        amount_words_end=_words(data.get("amount_words_end")),
        name_triggers=_words(data.get("name_triggers")),
        name_alone_triggers=_words(data.get("name_alone_triggers")),
        titles=_words(data.get("titles")),
        not_name_words=_words(data.get("not_name_words")),
        office_words=_words(data.get("office_words")),
        citations={str(key): _words(words) for key, words in (data.get("citations") or {}).items()},
        address_triggers=_words(data.get("address_triggers")),
        address_stops=_words(data.get("address_stops")),
        address_starts=_words(data.get("address_starts")),
        address_labels=_words(data.get("address_labels")),
        column_headings={
            str(kind): _words(words) for kind, words in (data.get("column_headings") or {}).items()
        },
        injection_phrases=_words(data.get("injection_phrases")),
    )


def _numbers(table: dict | None) -> dict[str, int]:
    result = {}
    for word, number in (table or {}).items():
        if not isinstance(number, int) or isinstance(number, bool):
            raise TypeError
        result[str(word).casefold()] = number
    return result


def _words(items: list | None) -> frozenset[str]:
    return frozenset(str(item).casefold() for item in items or [])
