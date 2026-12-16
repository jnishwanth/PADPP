"""Decides what kind of document this is, from its words. Nothing leaves the machine.

Each document type brings its own keywords, each with a weight (config/languages/*.yaml).
A type's score is the sum of the weights of the keywords found, each counted once. The type
with the top score wins, but only if the score is high enough and clearly ahead of the next
type. Otherwise the document is UNKNOWN, which is the safe answer: it gets the strictest
level, and no LLM will ever see it.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from padpp.doctypes import HANDLERS
from padpp.models import DocType, RawDocument

# A page of electricity bill words scores well above this. A letter that only mentions
# "electricity" scores 3.
MIN_SCORE = 6
# The winner must have at least this many times the score of the runner-up.
CLEAR_LEAD = 1.5
# A score this high gives full marks for confidence.
SURE_SCORE = 12


@dataclass(frozen=True)
class Classification:
    doc_type: DocType
    confidence: float  # a guide to how clear the call was, 0 to 1


def classify(doc: RawDocument, handlers: Mapping[DocType, object] | None = None) -> Classification:
    handlers = HANDLERS if handlers is None else handlers
    if doc.table is not None and DocType.STRUCTURED_DATA in handlers:
        # A spreadsheet is known by what it is, not by its words.
        return Classification(DocType.STRUCTURED_DATA, 1.0)
    text = " ".join(doc.text.casefold().split())
    scores = {doc_type: _score(text, handler.keywords) for doc_type, handler in handlers.items()}
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ranked or ranked[0][1] < MIN_SCORE:
        return Classification(DocType.UNKNOWN, 0.0)
    (best, top), second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0)
    if top < CLEAR_LEAD * second:
        return Classification(DocType.UNKNOWN, 0.0)
    # How far ahead of the runner-up, and how many keywords there were to go on.
    confidence = (top / (top + second)) * min(1.0, top / SURE_SCORE)
    return Classification(best, round(confidence, 2))


def evidence(doc: RawDocument, doc_type: DocType, handlers: Mapping[DocType, object]) -> int:
    """The keyword score of one type for this document: how much its own words point to it."""
    handler = handlers.get(doc_type)
    if handler is None:
        return 0
    return _score(" ".join(doc.text.casefold().split()), handler.keywords)


def _score(text: str, keywords: Mapping[str, int]) -> int:
    return sum(weight for phrase, weight in keywords.items() if _found(text, phrase))


def _found(text: str, phrase: str) -> bool:
    words = phrase.casefold().split()
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)"
    return re.search(pattern, text) is not None
