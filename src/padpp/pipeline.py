"""Runs one document through the steps and records each in the trace.

read -> classify -> rules -> check -> clean. For now `clean` hides only the fields the rules
read (the ones with a `kind`). Cleaning all of the text, and asking an LLM, come later.

An error inside a step leaves as `StepFailed`, which holds the step and the error's type and
nothing else. The error's own message may quote the document.
"""

import time
from contextlib import contextmanager
from decimal import Decimal

from padpp.classify.classifier import classify
from padpp.confidence import after_checks, gaps
from padpp.models import DocType, Field, Issue, Sensitivity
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
            doc = read_document(data, services.tools, services.sleep)
            record["pages"] = len(doc.pages)
            # A scanned page that gave no text is an unread page. It must not look like a page
            # that had nothing to say, so it is counted here and flagged in the result.
            record["unread_pages"] = unread = sum(
                p.is_scan and not p.text.strip() for p in doc.pages
            )
            not_read = [Issue("page_not_read", ())] if unread else []

        with self._step(trace, "classify") as record:
            found = classify(doc, services.handlers)
            record["document_type"] = str(found.doc_type)
            record["confidence"] = found.confidence
        if found.doc_type == DocType.UNKNOWN:
            # No rules, no cleaning: nothing is read, and nothing will be sent to an LLM.
            return Result(
                document_id, DocType.UNKNOWN, Sensitivity.RESTRICTED, {}, not_read, trace=trace
            )
        handler = services.handlers[found.doc_type]

        with self._step(trace, "rules") as record:
            fields = handler.extract(doc)
            record["found"] = sum(field.value is not None for field in fields.values())
            record["missing"] = len(fields) - record["found"]

        with self._step(trace, "check") as record:
            issues = handler.check(fields)
            fields = after_checks(fields, issues)
            missing = [name for name in gaps(fields, handler) if fields[name].value is None]
            record["issues"] = len(issues)

        level = handler.base_sensitivity
        with self._step(trace, "clean") as record:
            shown = self._clean(document_id, fields, level)
            record["tokens"] = sum(1 for field in shown.values() if field.token)

        problems = [Issue("required_field_missing", tuple(missing))] if missing else []
        return Result(document_id, found.doc_type, level, shown, not_read + issues, problems, trace)

    def _clean(self, document_id: str, fields: dict[str, Field], level: Sensitivity):
        """Each field with a kind becomes what the rules for its kind and level say: a token, a
        mask or nothing. The real values go to the vault, sealed with the document's own key."""
        rules, book, shown = self.services.rules, TokenBook(document_id), {}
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
        self.services.vault.save(book, level)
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
