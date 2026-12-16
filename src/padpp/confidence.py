"""How far to trust a value, and which values still need work.

The numbers are the design's (section 4): rules read digital text with 0.95 trust, OCR text with
0.90 times the engine's own confidence for the word, and an LLM's answer is held at 0.7 or less.
A failed check multiplies trust by 0.55, which drops a 0.95 value to about 0.52, below the 0.6
line at which the LLM is asked, so a misread value gets a second reader.
"""

from dataclasses import replace

from padpp.models import Field, Issue, Source

ASK_LLM = 0.6  # below this a required field counts as a gap, and the LLM is asked
REVIEW = 0.75  # below this a person is asked to look
LLM_CAP = 0.7  # an LLM's answer is never trusted more than this
DIGITAL = 0.95
OCR = 0.90
FAILED_CHECK = 0.55
# Checks that only ask for a look: the number is odd but may be true, as when a meter is replaced.
WARNINGS = frozenset({"meter_went_backwards"})


def base_confidence(source: Source, word_confidence: float) -> float:
    word = min(1.0, max(0.0, word_confidence))
    if source is Source.deterministic:
        return DIGITAL
    if source is Source.ocr_rule:
        return OCR * word
    return min(LLM_CAP, word)


def after_checks(fields: dict[str, Field], issues: list[Issue]) -> dict[str, Field]:
    """The fields with failed checks counted. The ones passed in are not changed."""
    lowered: set[str] = set()
    warned: set[str] = set()
    for issue in issues:
        (warned if issue.code in WARNINGS else lowered).update(issue.fields)
    result = {}
    for name, field in fields.items():
        if field.value is None:  # a missing value is a gap, which gaps() reports
            result[name] = field
            continue
        confidence = field.confidence * FAILED_CHECK if name in lowered else field.confidence
        review = field.needs_review or name in lowered or name in warned or confidence < REVIEW
        result[name] = replace(field, confidence=confidence, needs_review=review)
    return result


def gaps(fields: dict[str, Field], handler) -> list[str]:
    """The required fields that are missing or below the line at which the LLM is asked.

    A field the board is known never to charge is left out: asking an LLM for a charge that
    isn't there only invites an invented number.
    """
    never = getattr(handler, "not_charged", lambda _fields: frozenset())(fields)
    # Fields that are optional to the rules but worth an LLM's look when still missing.
    asked = getattr(handler, "asked_when_missing", frozenset())
    return [
        spec.name
        for spec in handler.fields
        if (spec.required or spec.name in asked)
        and spec.name not in never
        and (
            (field := fields.get(spec.name)) is None
            or field.value is None
            or field.confidence < ASK_LLM
        )
    ]
