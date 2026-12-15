"""Runs one document through the steps and records each in the trace.

read -> classify -> rules -> check -> clean. `clean` is where privacy happens: the text is made
safe against fake tokens, every detector looks through it, the level is decided from what they
find, and the fields and the whole text are cleaned. The cleaned text goes out on the result for
the gateway. Asking an LLM comes later.

An error inside a step leaves as `StepFailed`, which holds the step and the error's type and
nothing else. The error's own message may quote the document.
"""

import time
from collections import Counter
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

from padpp.classify.classifier import classify
from padpp.confidence import after_checks, gaps
from padpp.models import DocType, Field, Issue, Kind, Sensitivity
from padpp.privacy.cleaner import DetectionUnavailable, clean, neutralise
from padpp.privacy.sensitivity import decide_sensitivity
from padpp.privacy.tokens import TokenBook
from padpp.readers.base import ReadError
from padpp.readers.document import read_document
from padpp.results import Result, Shown, json_value
from padpp.services import Services
from padpp.storage.files import OriginalGone


class StepFailed(Exception):
    """A step crashed. `step` is its name and `error` the name of the error's class."""

    def __init__(self, step: str, error: str):
        super().__init__(step)  # the message is the step only
        self.step = step
        self.error = error


class Pipeline:
    def __init__(self, services: Services):
        self.services = services

    def process(self, document_id: str) -> Result:
        services, trace = self.services, []

        with self._step(trace, "read") as record:
            try:
                data, _name = services.files.load(document_id)
            except OriginalGone:
                raise ReadError("original_gone") from None
            doc = read_document(data, services.tools)
            record["pages"] = len(doc.pages)

        with self._step(trace, "classify") as record:
            classified = classify(doc, services.handlers)
            record["document_type"] = str(classified.doc_type)
            record["confidence"] = classified.confidence
        found_type = classified.doc_type
        if found_type == DocType.UNKNOWN:
            # No rules, no cleaning: nothing is read, and nothing will be sent to an LLM.
            return Result(document_id, DocType.UNKNOWN, Sensitivity.RESTRICTED, {}, trace=trace)
        handler = services.handlers[found_type]

        with self._step(trace, "rules") as record:
            fields = handler.extract(doc)
            record["found"] = sum(field.value is not None for field in fields.values())
            record["missing"] = len(fields) - record["found"]

        with self._step(trace, "check") as record:
            issues = handler.check(fields)
            fields = after_checks(fields, issues)
            missing = [name for name in gaps(fields, handler) if fields[name].value is None]
            record["issues"] = len(issues)

        with self._step(trace, "clean") as record:
            # Neutralised first, so the detectors and `clean` read the same text, and so that
            # what a document prints as a token is never one of ours.
            text = neutralise(doc.text)
            language = doc.pages[0].language if doc.pages else "en"
            allowed = _allowed(fields)
            found = services.finder.find(text, language, known=_known(fields), allowed=allowed)
            kinds = {f.kind for f in found} | _kinds(fields)
            level = max(
                handler.base_sensitivity,
                decide_sensitivity(found_type, kinds, handler.base_sensitivity),
            )
            book = TokenBook(document_id)
            shown = self._shown(book, fields, level)
            record["tokens"] = sum(1 for field in shown.values() if field.token)
            clean_text, problems = None, []
            try:
                clean_text = clean(
                    text,
                    found,
                    book,
                    services.rules,
                    level,
                    allowed,
                    ready=services.finder.ready,
                )
            except DetectionUnavailable:
                # A detector is missing, so the text was not fully searched. Nothing is made
                # from it: no CleanText, so nothing can be sent to an LLM.
                record["pii_detection"] = "unavailable"
                problems.append(Issue("pii_detection_unavailable", ()))
            record["hidden"] = dict(Counter(str(f.kind) for f in found))
            services.vault.save(book, level)

        warnings = [*issues, *problems]
        errors = [Issue("required_field_missing", tuple(missing))] if missing else []
        return Result(document_id, found_type, level, shown, warnings, errors, trace, clean_text)

    def _shown(self, book: TokenBook, fields: dict[str, Field], level: Sensitivity):
        """Each field with a kind becomes what the rules for its kind and level say: a token, a
        mask or nothing. The real values reach the vault when the book is saved."""
        rules, shown = self.services.rules, {}
        for name, field in fields.items():
            token, value = None, json_value(field.value)
            if field.kind is not None and field.value is not None:
                original = _as_text(field.value)
                token = book.token_for(field.kind, original)
                how = rules.rule(field.kind, level).output
                value = {"token": token, "mask": rules.mask(field.kind, original), "remove": None}[
                    how
                ]
            shown[name] = Shown(
                value, field.confidence, field.source.value, field.needs_review, token
            )
        return shown

    @staticmethod
    @contextmanager
    def _step(trace: list[dict], name: str):
        record: dict = {"step": name}
        started = time.monotonic()
        try:
            yield record
        except ReadError:
            raise  # its code is what the user is told
        except Exception as crash:  # noqa: BLE001 - only the type of the error is kept
            raise StepFailed(name, type(crash).__name__) from None
        record["ms"] = int((time.monotonic() - started) * 1000)
        trace.append(record)


def _as_text(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, Decimal) else str(value)


def _known(fields: dict[str, Field]) -> list[tuple[Kind, str]]:
    """The personal values the rules read, so that every other place they are printed is hidden."""
    return [
        (field.kind, _as_text(field.value))
        for field in fields.values()
        if field.kind is not None and field.value is not None
    ]


def _kinds(fields: dict[str, Field]) -> set[Kind]:
    return {kind for kind, _ in _known(fields)}


def _allowed(fields: dict[str, Field]) -> frozenset[str]:
    """The digits of the dates and amounts the rules recognised, so that the finder's safety net
    does not hide them as unexplained numbers. An ID the detectors know is never let off by
    this: the net only looks at what no detector has already found."""
    digits = set()
    for field in fields.values():
        value = field.value
        if isinstance(value, Decimal):
            digits |= {_digits(f"{value:.2f}"), _digits(f"{value.normalize():f}")}
        elif isinstance(value, date):
            # Printed day first, year first or month first: the digits are the same dates.
            d, m, y = f"{value.day:02d}", f"{value.month:02d}", f"{value.year:04d}"
            digits |= {d + m + y, y + m + d, m + d + y}
    return frozenset(digits)


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())
