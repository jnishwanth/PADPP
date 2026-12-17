"""A document of none of the known types, read by the LOCAL model: it names the kind of document
and the fields it holds, so that no new type or template has to be written for it.

It is tried when the keywords and the type suggestion (suggest.py) both left the document UNKNOWN,
or when a type's rules left required fields empty and the local model says plainly that the
document is not of that type (not_what_it_seems), and only when all of these hold:
- a local model is set up (PADPP_LOCAL_LLM_URL). The request is RESTRICTED, which the policy
  sends to the local zone only, never to an external one;
- the document is not a table, has text, and holds nothing that reads as an order to an AI;
- every detector ran, so the text sent is cleaned (the gateway also scans it last).

What comes back is kept on the strictest terms, because no rule knows which of these fields are
personal:
- the gateway keeps only plain field names, values that are in the text, and a kind of at most
  four words that are in the text too (gateway.py);
- every value is hidden from viewers: it is shown as a token, and the vault keeps it for a
  privileged user. A value the cleaning hid keeps its own kind; any other is a CODE;
- the document is RESTRICTED and every field is flagged for review;
- the finder looks at the kind and the field names, which viewers see as they are: a name it
  flags is dropped, and a kind it flags, or a finder that cannot look, refuses the whole answer.
With no kind, the document stays UNKNOWN, as before.
"""

import unicodedata
from typing import ClassVar

from padpp.doctypes.base import FieldSpec, Handler
from padpp.gateway.gateway import GapRequest, Outcome
from padpp.gateway.grounding import TOKEN
from padpp.gateway.injection import looks_like_instructions
from padpp.gateway.prompts import DESCRIBED
from padpp.languages import get_language
from padpp.models import Field, Kind, RawDocument, Sensitivity, Source
from padpp.privacy.cleaner import DetectionUnavailable, clean
from padpp.privacy.searched import search
from padpp.privacy.tokens import TokenBook

# About four pages. A small local model reads no more well, and the worker has a time limit.
READ_FIRST = 12_000
# The field that holds the kind, shown to viewers as it is. A model's field of the same name is
# dropped, so it cannot stand in for the kind.
KIND_FIELD = "document_kind"
# The question a confirm request asks, and how much of the document it shows.
IS_IT = FieldSpec("is_it", "text")
CONFIRM_FIRST = 4000
# The gateway needs a field to name; a discover request asks for its own shape instead.
ASKED = FieldSpec(KIND_FIELD, "text")
# How far to trust a value the model chose; every field is flagged for review all the same.
CONFIDENCE = 0.5


class Generic(Handler):
    """The handler the pipeline uses for a GENERIC document. It is not in HANDLERS: it has no
    keywords, so the keywords can never choose it, and its rules read nothing."""

    keywords: ClassVar[dict[str, int]] = {}
    fields: tuple[FieldSpec, ...] = ()
    base_sensitivity = Sensitivity.RESTRICTED
    uses_llm = False  # the fill step is not used; discover asks the model instead

    def extract(self, doc: RawDocument) -> dict[str, Field]:
        return {}

    def check(self, fields: dict[str, Field]) -> list:
        return []

    def sections(self, doc: RawDocument, missing: list[str]) -> list[tuple[int, int]]:
        return [(0, min(len(doc.text), READ_FIRST))]


GENERIC = Generic()


def may_try(services, doc: RawDocument) -> bool:
    """True if a document the keywords could not type may be shown to the local model."""
    if services.settings.local_llm_url is None or doc.table is not None or not doc.text.strip():
        return False
    return not looks_like_instructions(doc.text, services.settings.config_folder / "languages")


def not_what_it_seems(services, document_id: str, doc: RawDocument, doc_type, cleaned, record):
    """True if the local model is sure a document the keywords typed is not of that type: a gift
    deed has the words of a sale deed. Asked only when the type's rules left a required field
    empty, and the caller then reads it as GENERIC, which is RESTRICTED. Only a plain "no" moves
    it: unsure, any other answer, a failure or no local model leaves the type as it is.

    The text is cleaned again at RESTRICTED, into a book of its own, so the tokens of this one
    prompt never reach the vault. The dates and amounts the rules read stay readable, as in the
    pipeline's own clean: the gateway's last scan refuses a prompt with a long number nobody
    explained, and a bill's dates are eight digits."""
    if str(doc_type) not in DESCRIBED or not may_try(services, doc):
        return False
    words = services.settings.config_folder / "languages"
    language = doc.pages[0].language if doc.pages else "en"
    try:
        titles = get_language(language, words).titles
    except KeyError:
        titles = get_language("en", words).titles
    try:
        text = clean(
            doc.text,
            cleaned.searched,
            TokenBook(document_id, titles),
            services.rules,
            Sensitivity.RESTRICTED,
            cleaned.allowed,
            [(0, min(len(doc.text), CONFIRM_FIRST))],
        )
    except DetectionUnavailable:
        return False
    answer = services.gateway.ask(
        GapRequest(
            document_id, Sensitivity.RESTRICTED, (IS_IT,), text, "confirm", about=str(doc_type)
        )
    )
    said = answer.values.get(IS_IT.name)
    record.update(confirm_outcome=str(answer.outcome), confirm_answer=said)
    return answer.outcome == Outcome.ok and said == "no"


def discover(services, document_id: str, doc: RawDocument, cleaned, record: dict):
    """The kind and the fields the local model found, as Fields ready to be shown, or None.
    `cleaned` is what the pipeline's clean step made; its book gets any new tokens."""
    record["used"] = False
    try:
        text = clean(
            doc.text,
            cleaned.searched,
            cleaned.book,
            services.rules,
            Sensitivity.RESTRICTED,
            cleaned.allowed,
            GENERIC.sections(doc, []),
        )
    except DetectionUnavailable:
        record["skipped"] = "pii_detection_unavailable"
        return None
    answer = services.gateway.ask(
        GapRequest(document_id, Sensitivity.RESTRICTED, (ASKED,), text, "discover")
    )
    record["used"] = not answer.outcome.startswith("blocked")
    record.update(
        model=answer.provider, policy=answer.policy, outcome=str(answer.outcome), asked="discover"
    )
    if answer.outcome != Outcome.ok or not answer.kind:
        return None
    flagged = _personal_words(services, answer.kind, list(answer.values), cleaned.language)
    if flagged is None:
        # The kind is shown to viewers as it is, so it may hold nothing personal, and a finder
        # that could not look counts as one that found something.
        record["refused"] = "personal_value_in_kind"
        return None
    fields = {KIND_FIELD: Field(answer.kind, CONFIDENCE, Source.local_model, needs_review=True)}
    for name, value in answer.values.items():
        if name != KIND_FIELD and name not in flagged:
            fields[name] = _hidden(value, text)
    if flagged:
        record["names_dropped"] = len(flagged)
    record["found"] = len(fields) - 1
    return fields


def _personal_words(services, kind: str, names: list[str], language: str) -> set[str] | None:
    """The field names the finder sees something personal in, or None if it sees something in
    the kind or could not look. Kind and names are shown to viewers as they are, and the model
    may have copied into them a value the cleaning missed. They are searched as one text, one to
    a line, with spaces for underscores, so a name reads as the words it is made of."""
    lines = [kind, *(name.replace("_", " ") for name in names)]
    try:
        looked = search(services.finder, "\n".join(lines), language)
    except DetectionUnavailable:
        return None
    if not looked.ready:
        return None
    flagged, start = set(), 0
    for index, line in enumerate(lines):
        end = start + len(line)
        if any(f.start < end and f.end > start for f in looked.findings):
            if index == 0:
                return None
            flagged.add(names[index - 1])
        start = end + 1
    return flagged


def _hidden(value: str, text) -> Field:
    """A value as a field that is always hidden. A lone token is the value the cleaning hid,
    with its kind; anything else has the tokens in it put back and is hidden whole as a CODE.
    The gateway has made sure every token in it is one the cleaning made."""
    plain = unicodedata.normalize("NFKC", value).strip()
    hidden = text.originals.get(plain)
    if hidden is not None:
        kind, original = hidden
    else:
        kind = Kind.CODE
        original = TOKEN.sub(lambda m: text.originals.get(m[0], (None, m[0]))[1], plain)
    return Field(original, CONFIDENCE, Source.local_model, kind=kind, needs_review=True)
