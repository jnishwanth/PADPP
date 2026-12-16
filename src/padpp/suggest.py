"""A type for a document the keywords could not type, suggested by the LOCAL model.

The brief allows a small local model to classify (section 4.2). It is asked only when all of
these hold, and otherwise the document stays UNKNOWN, as before:
- a local model is set up (PADPP_LOCAL_LLM_URL). The request is RESTRICTED, which the policy
  sends to the local zone only, never to an external one;
- the document is not a table, has text, and holds nothing that reads as an order to an AI;
- every detector ran, so the text it is sent is fully cleaned (the gateway also scans it last).

The answer must be one of a fixed list of types, and the keywords must have found at least one
word of that type: a model alone cannot type a document. The level is not the model's to set:
the caller keeps the document RESTRICTED and flags every field for review.
"""

from padpp.classify.classifier import evidence
from padpp.doctypes.base import FieldSpec
from padpp.gateway.gateway import GapRequest, Outcome
from padpp.gateway.injection import looks_like_instructions
from padpp.gateway.prompts import TYPES
from padpp.languages import get_language
from padpp.models import DocType, RawDocument, Sensitivity
from padpp.privacy.cleaner import DetectionUnavailable, clean
from padpp.privacy.searched import search
from padpp.privacy.tokens import TokenBook

# Enough of a document to tell its kind; the rest adds cost, not certainty.
READ_FIRST = 4000
FIELD = FieldSpec("document_type", "text")


def suggest_type(services, document_id: str, doc: RawDocument, record: dict) -> DocType:
    """The type the local model chose, or UNKNOWN. `record` is the classify step's trace."""
    text = doc.text
    if services.settings.local_llm_url is None or doc.table is not None or not text.strip():
        return DocType.UNKNOWN
    words = services.settings.config_folder / "languages"
    if looks_like_instructions(text, words):
        return DocType.UNKNOWN
    language = doc.pages[0].language if doc.pages else "en"
    try:
        titles = get_language(language, words).titles
    except KeyError:
        titles = get_language("en", words).titles
    searched = search(services.finder, text, language)
    # A book of its own: its tokens exist only in this prompt and never reach the vault.
    book = TokenBook(document_id, titles)
    try:
        cleaned = clean(
            text,
            searched,
            book,
            services.rules,
            Sensitivity.RESTRICTED,
            frozenset(),
            [(0, min(len(text), READ_FIRST))],
        )
    except DetectionUnavailable:
        return DocType.UNKNOWN
    answer = services.gateway.ask(
        GapRequest(document_id, Sensitivity.RESTRICTED, (FIELD,), cleaned, "classify")
    )
    record.update(asked="local_model", outcome=str(answer.outcome), policy=answer.policy)
    chosen = answer.values.get(FIELD.name)
    if answer.outcome != Outcome.ok or chosen not in TYPES:
        return DocType.UNKNOWN
    doc_type = DocType(chosen)
    if evidence(doc, doc_type, services.handlers) <= 0:
        record["refused"] = "no_keyword_evidence"
        return DocType.UNKNOWN
    record.update(suggested_by="local_model", suggested_type=str(doc_type))
    return doc_type
