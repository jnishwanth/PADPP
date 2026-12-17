"""The rules for sale deeds.

A deed is split into parts first (sections.py), then each field is read from the part it can be
in: the sellers and buyers from the opening, the price from the sentence that has it, the
property and its four sides from the schedule, the witnesses from the end. The words that find
each part and field are in the language file, so a deed worded another way needs a word added
there. Several sellers and buyers are a list: sellers.0.name, sellers.1.name, and so on.
"""

from pathlib import Path

from padpp.confidence import base_confidence
from padpp.doctypes.base import FieldSpec, Handler
from padpp.doctypes.labels import span_confidence
from padpp.doctypes.sale_deed import reading
from padpp.doctypes.sale_deed.checks import check_deed
from padpp.doctypes.sale_deed.parties import PARTY_KINDS, parse_parties, parse_witnesses
from padpp.doctypes.sale_deed.sections import readable_text, split_sections
from padpp.languages import Language, get_language
from padpp.models import DocType, Field, Issue, Kind, RawDocument, Sensitivity, Source

PARTY_DETAILS = ("name", "relation", "relative_name", "age", "address", "aadhaar", "pan")
SIDES = ("north", "south", "east", "west")
PROPERTY = {
    "survey_number": Kind.SURVEY_NO,
    "plot_number": Kind.PLOT_NO,
    "area": Kind.EXTENT,
    "area_unit": Kind.EXTENT,
    "village": Kind.PLACE,
    "taluk": Kind.PLACE,
    "district": Kind.PLACE,
}


def _party_specs(group: str) -> list[FieldSpec]:
    """The first seller or buyer. Every deed has one of each; the others are found when printed
    and have the same details."""
    types = {"age": "int"}
    return [
        FieldSpec(
            f"{group}.0.{detail}",
            types.get(detail, "text"),
            required=detail in ("name", "relative_name"),
            kind=PARTY_KINDS[detail],
        )
        for detail in PARTY_DETAILS
    ]


FIELDS = (
    FieldSpec("document_number", "text"),
    FieldSpec("registration_date", "date"),
    FieldSpec("sub_registrar_office", "text"),
    FieldSpec("sale_consideration", "amount", kind=Kind.AMOUNT),
    FieldSpec("consideration_in_words", "amount", required=False, kind=Kind.AMOUNT),
    # Duty and fee are a share of the price, so they give it away.
    FieldSpec("stamp_duty", "amount", kind=Kind.AMOUNT),
    FieldSpec("registration_fee", "amount", kind=Kind.AMOUNT),
    *_party_specs("sellers"),
    *_party_specs("buyers"),
    *[
        FieldSpec(f"property.{name}", "text", required=name not in ("plot_number",), kind=kind)
        for name, kind in PROPERTY.items()
    ],
    # A side's wording is kept and only a name or number inside it is hidden (free_text), so it
    # has no kind of its own.
    *[FieldSpec(f"boundaries.{side}", "text") for side in SIDES],
    FieldSpec("witnesses.0", "text", kind=Kind.PERSON),
    FieldSpec("witnesses.1", "text", required=False, kind=Kind.PERSON),
)
_KINDS = {spec.name: spec.kind for spec in FIELDS}
_SECTION_OF = {
    "document_number": "header",
    "registration_date": "header",
    "sub_registrar_office": "header",
    "stamp_duty": "header",
    "registration_fee": "header",
    "sale_consideration": "consideration",
    "consideration_in_words": "consideration",
    "sellers": "parties",
    "buyers": "parties",
    "property": "schedule",
    "boundaries": "schedule",
    "witnesses": "witnesses",
}


class SaleDeed(Handler):
    doc_type = DocType.SALE_DEED
    base_sensitivity = Sensitivity.RESTRICTED
    fields = FIELDS
    uses_llm = True

    def __init__(self, languages: Path | None = None):
        """`languages` is the folder config/languages. Nothing is read until it is needed, so the
        package can list this type at import time without opening a file."""
        self._languages = languages

    def for_config(self, config: Path) -> "SaleDeed":
        """What `handlers_for` calls: this type, made to read that config folder."""
        made = SaleDeed(Path(config) / "languages")
        try:
            english = made._language("en")
        except KeyError:
            raise ValueError("the language file is missing") from None
        if not english.labels.get("sale_deed"):
            raise ValueError("the language file has no deed labels")
        return made

    @property
    def keywords(self) -> dict[str, int]:
        return dict(self._language("en").keywords.get("sale_deed", {}))

    def _language(self, code: str) -> Language:
        """The words of a language, from this handler's folder. An unknown code gives English."""
        try:
            return get_language(code, self._languages)
        except KeyError:
            return get_language("en", self._languages)

    # ---- extract ----

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        code = doc.pages[0].language if doc.pages else "en"
        language = self._language(code)
        text = readable_text(doc)
        parts = split_sections(doc, language)
        trust = _Trust(doc)
        whole = (0, len(text))
        header = parts["header"] if parts["header"][0] < parts["header"][1] else whole

        found: dict[str, tuple | None] = {
            "document_number": reading.document_number(text, header, language),
            "registration_date": reading.registration_date(text, header, language, code),
            "sub_registrar_office": reading.office(text, header, language),
            "stamp_duty": reading.fee(text, header, language, "stamp_duty"),
            "registration_fee": reading.fee(text, header, language, "registration_fee"),
        }
        found["sale_consideration"], found["consideration_in_words"] = reading.price(
            text, parts["consideration"], language
        )
        found |= self._people(text, parts, language)
        found |= self._property(text, parts, whole, language)
        out = {spec.name: Field(None, 0.0, Source.deterministic, spec.kind) for spec in FIELDS}
        for name, hit in found.items():
            if hit is not None:
                out[name] = self._field(name, hit, trust)
            elif name not in out:
                out[name] = Field(None, 0.0, Source.deterministic, self._kind(name))
        return out

    def _people(self, text, parts, language) -> dict[str, tuple | None]:
        start, end = (
            parts["parties"] if parts["parties"][0] < parts["parties"][1] else (0, len(text))
        )
        sellers, buyers = parse_parties(text[start:end], language)
        found: dict[str, tuple | None] = {}
        for group, people in (("sellers", sellers), ("buyers", buyers)):
            for number, person in enumerate(people):
                for detail in PARTY_DETAILS:
                    value = getattr(person, detail)
                    span = person.spans.get(detail)
                    found[f"{group}.{number}.{detail}"] = (
                        (value, start + span[0], start + span[1])
                        if value is not None and span
                        else None
                    )
        first, last = parts["witnesses"]
        for number, (name, a, b) in enumerate(parse_witnesses(text[first:last], language)):
            found[f"witnesses.{number}"] = (name, first + a, first + b)
        return found

    def _property(self, text, parts, whole, language) -> dict[str, tuple | None]:
        schedule = parts["schedule"] if parts["schedule"][0] < parts["schedule"][1] else whole
        sides = reading.boundaries(text, schedule, language)
        # The property is described before the first side is named.
        described = (schedule[0], min((hit[1] for hit in sides.values()), default=schedule[1]))
        found: dict[str, tuple | None] = {
            f"property.{name}": hit
            for name, hit in reading.property_parts(text, described, language).items()
        }
        found |= {f"boundaries.{side}": sides.get(side) for side in SIDES}
        return found

    def _field(self, name: str, hit: tuple, trust: "_Trust") -> Field:
        value, start, end = hit
        confidence, scan = trust(start, end)
        source = Source.ocr_rule if scan else Source.deterministic
        return Field(
            value,
            base_confidence(source, confidence),
            source,
            self._kind(name),
            free_text=name.startswith("boundaries."),
        )

    @staticmethod
    def _kind(name: str) -> Kind | None:
        if name in _KINDS:
            return _KINDS[name]
        if name.startswith("witnesses."):
            return Kind.PERSON
        return PARTY_KINDS.get(name.rsplit(".", 1)[-1])

    # ---- check, sections ----

    def check(self, fields: dict[str, Field]) -> list[Issue]:
        return check_deed(fields)

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        """The parts of the deed worth showing an LLM to fill the missing fields: each field's own
        part, once. A field whose part could not be found gets the whole text."""
        code = doc.pages[0].language if doc.pages else "en"
        parts = split_sections(doc, self._language(code))
        wanted = set()
        for name in missing:
            span = parts.get(_SECTION_OF.get(name.split(".")[0], ""), (0, 0))
            wanted.add(span if span[0] < span[1] else (0, len(doc.text)))
        return sorted(wanted)


class _Trust:
    """How far to trust the text at a position: the lowest word confidence there, and whether
    the page is a scan. The pages stand in the text one after the other, two line breaks apart."""

    def __init__(self, doc: RawDocument):
        self._pages = []
        at = 0
        for page in doc.pages:
            if page.text:
                self._pages.append((at, page))
                at += len(page.text) + len("\n\n")

    def __call__(self, start: int, end: int) -> tuple[float, bool]:
        lowest, scan = 1.0, False
        for at, page in self._pages:
            low, high = max(start, at) - at, min(end, at + len(page.text)) - at
            if low < high:
                lowest = min(lowest, span_confidence(page, low, high))
                scan = scan or page.is_scan
        return lowest, scan
