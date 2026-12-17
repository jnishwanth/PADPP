"""The rules for public notices (notifications, circulars, orders).

A notice holds nothing personal by design, so no field here has a kind. What it can hold is the
name of an officer, and the privacy steps find that in the text, not in these rules. The fields
that can hold a person's words (title, issuing authority, summary) are free text (`free_text`):
their wording stays, and what the finder found inside them is hidden. A reference number and a
date are not, since a detector's guess at a bare code would hide a public value.
The words that label a field come from the language file. Nothing in this file prints a label.
"""

import re
from functools import cached_property
from pathlib import Path

from padpp.confidence import base_confidence
from padpp.doctypes.base import FieldSpec, Handler
from padpp.doctypes.labels import span_confidence
from padpp.languages import Language, get_language
from padpp.models import DocType, Field, Issue, Page, RawDocument, Sensitivity, Source
from padpp.values.dates import parse_date

FIELDS = (
    FieldSpec("title", "text"),
    FieldSpec("issuing_authority", "text"),
    FieldSpec("date", "date"),
    FieldSpec("reference_number", "text"),
    # Not required: it is written for every notice, and an LLM is not asked to "fill" it.
    FieldSpec("summary", "text", required=False),
)
MAX_SUMMARY_WORDS = 60
# A line of fewer words than this is a heading or a label, not the start of the body.
MIN_BODY_WORDS = 8
# A line indented this much, after the first, starts a new paragraph.
NEW_PARAGRAPH_INDENT = 3
_CLAUSE = re.compile(r"\s*(?:\d+|[a-z]|[ivx]+)[).]\s")
# A reference printed with a slash in it ("RD/83/NJFJ/2026"), as it stands after its label.
_CODE = r"[\w.\-]+(?:/[\w.\-]+)+"
_ANY_VALUE = r"(?=\S*\d)\S+"
_REST_OF_LINE = r"[^\n]*\S"
_AFTER_LABEL = r"\s*[:.\-]*\s*"
_LABELLED_LINE = re.compile(r"[^\n:]{1,40}:")


class PublicNotice(Handler):
    doc_type = DocType.PUBLIC_NOTICE
    base_sensitivity = Sensitivity.PUBLIC
    # A notice prints the address of the office that issued it. That address is public, so a
    # model's address naming an office is not hidden in it (privacy/offices.py).
    office_addresses_are_public = True
    fields = FIELDS
    uses_llm = True
    # Tells the pipeline to ask an LLM for the summary, once the text for it is ready.
    summarises = True

    def __init__(self, languages: Path | None = None):
        """`languages` is the folder of language files. None is the one that comes with the code."""
        self._languages = languages

    def for_config(self, config: Path) -> "PublicNotice":
        """What `handlers_for` calls: this type, made to read that config folder."""
        return PublicNotice(config / "languages")

    @cached_property
    def keywords(self) -> dict[str, int]:
        # Read on first use, so that importing the package opens no file.
        return dict(self._language("en").keywords.get("public_notice", {}))

    def _language(self, code: str) -> Language:
        try:
            return get_language(code, self._languages)
        except KeyError:
            return get_language("en", self._languages)

    def _labels(self, page_language: str, name: str) -> list[str]:
        labels = self._language(page_language).labels.get("public_notice", {}).get(name, [])
        return sorted(labels, key=len, reverse=True)

    # ---- extract ----

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        pages = [page for page in doc.pages if page.text]
        found = {
            "title": self._labelled(pages, "title", _REST_OF_LINE),
            "issuing_authority": self._authority(pages),
            "date": self._date(pages),
            "reference_number": self._labelled(pages, "reference_number", _ANY_VALUE, True),
            "summary": self._summary(pages),
        }
        return {
            spec.name: found[spec.name] or Field(None, 0.0, Source.deterministic) for spec in FIELDS
        }

    def check(self, fields: dict[str, Field]) -> list[Issue]:
        return []

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        return [(0, len(doc.text))] if doc.text else []

    def cap_summary(self, text: str) -> str:
        """At most 60 words, in single spaces."""
        return " ".join(text.split()[:MAX_SUMMARY_WORDS])

    def summary_of(self, text: str) -> str | None:
        """The first paragraph of a text, in at most 60 words."""
        found = _first_paragraph(text, self._labelled_line)
        return self.cap_summary(text[found[0] : found[1]]) if found else None

    def public_values(self, text: str) -> set[str]:
        """What a notice prints that is public although the safety net would hide it: a reference
        (a code with a slash in it, after a reference label such as "No:" or "Notification No."),
        and a date after a date label ("dated: 07-10-2026"). Each is given as it is printed,
        and a number with separators also as its bare digits. Anything else, a bare number
        included, is left for the privacy steps to hide, which only makes the notice less public.

        This reads the text, not the fields, so it holds when the rules found nothing."""
        found: set[str] = set()
        if pattern := self._label_pattern("reference_number", "en", rf"{_AFTER_LABEL}({_CODE})"):
            found |= {m[1] for m in pattern.finditer(text)}
        if pattern := self._label_pattern("date", "en", rf"{_AFTER_LABEL}([^\n]+)"):
            for hit in pattern.finditer(text):
                if printed := _printed_date(hit[1]):
                    found |= {printed, "".join(c for c in printed if c.isdigit())}
        return found

    # ---- fields ----

    def _label_pattern(self, name: str, language: str, tail: str, line_start: bool = False):
        labels = self._labels(language, name)
        if not labels:
            return None
        words = "|".join(r"\s+".join(map(re.escape, label.split())) for label in labels)
        head = r"(?m:^[ \t]*)" if line_start else r"(?<!\w)"
        return re.compile(rf"{head}(?:{words})(?!\w){tail}", re.IGNORECASE)

    def _labelled(self, pages, name, value, line_start=False) -> Field | None:
        for page in pages:
            pattern = self._label_pattern(
                name, page.language, rf"{_AFTER_LABEL}({value})", line_start
            )
            if pattern and (hit := pattern.search(page.text)):
                text = " ".join(hit[1].split())
                return _field(page, text, *hit.span(1), free_text=name == "title")
        return None

    def _labelled_line(self, line: str) -> bool:
        """Whether a line is a label and its value, such as "Subject: ..." or "Reference: ..."."""
        stripped = line.strip().casefold()
        return any(
            stripped.startswith(label.casefold())
            for name in ("title", "reference_number", "date")
            for label in self._labels("en", name)
        ) and bool(_LABELLED_LINE.match(line.strip()))

    def _authority(self, pages) -> Field | None:
        for page in pages:
            starts = self._labels(page.language, "issuing_authority")
            for line in re.finditer(r"[^\n]+", page.text):
                shown = line[0].strip()
                if any(shown.casefold().startswith(label.casefold()) for label in starts):
                    start = line.start() + line[0].index(shown)
                    cell = re.split(r"\s{2,}", shown)[0]
                    return _field(page, cell, start, start + len(cell), free_text=True)
        return None

    def _date(self, pages) -> Field | None:
        for page in pages:
            code = page.language
            pattern = self._label_pattern("date", code, rf"{_AFTER_LABEL}([^\n]+)")
            for hit in pattern.finditer(page.text) if pattern else ():
                if printed := _printed_date(hit[1], code):
                    start = hit.start(1)
                    return _field(page, parse_date(printed, code), start, start + len(printed))
        return None

    def _summary(self, pages) -> Field | None:
        for page in pages:
            if found := _first_paragraph(page.text, self._labelled_line):
                text = self.cap_summary(page.text[found[0] : found[1]])
                return _field(page, text, *found, free_text=True)
        return None


def _printed_date(after_label: str, language: str = "en") -> str | None:
    """The date at the start of the text after a date label, as printed ("07-10-2026")."""
    words = after_label.split()
    for count in range(min(4, len(words)), 0, -1):
        if parse_date(" ".join(words[:count]), language):
            return " ".join(words[:count])
    return None


def _first_paragraph(text: str, is_label) -> tuple[int, int] | None:
    """Where the first paragraph of the body is: from the first line of a sentence's length that
    is not a label and its value, up to a blank line, a numbered clause or an indented line."""
    start = end = None
    at = 0
    for shown in text.split("\n"):
        line_start, at = at, at + len(shown) + 1
        if start is None:
            if len(shown.split()) >= MIN_BODY_WORDS and not is_label(shown):
                start, end = line_start + len(shown) - len(shown.lstrip()), line_start + len(shown)
            continue
        indent = len(shown) - len(shown.lstrip())
        if not shown.strip() or _CLAUSE.match(shown) or indent >= NEW_PARAGRAPH_INDENT:
            break
        end = line_start + len(shown)
    return (start, end) if start is not None else None


def _field(page: Page, value: object, start: int, end: int, free_text: bool = False) -> Field:
    source = Source.ocr_rule if page.is_scan else Source.deterministic
    confidence = base_confidence(source, span_confidence(page, start, end))
    return Field(value, confidence, source, free_text=free_text)
