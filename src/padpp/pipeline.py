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

from padpp.classify.classifier import classify
from padpp.confidence import after_checks, gaps
from padpp.gateway.injection import looks_like_instructions
from padpp.models import DocType, Field, Issue, Sensitivity
from padpp.privacy.cleaner import DetectionUnavailable, clean
from padpp.privacy.crypto import KeyGone
from padpp.privacy.fields import allowed_of, as_text, kinds_of, known_of
from padpp.privacy.inline import hide_inside
from padpp.privacy.fingerprints import id_fingerprints
from padpp.privacy.searched import search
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
            except (OriginalGone, KeyGone):
                # Deleted on time, or erased, before the worker came to it.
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
            classified = classify(doc, services.handlers)
            record["document_type"] = str(classified.doc_type)
            record["confidence"] = classified.confidence
        found_type = classified.doc_type
        if found_type == DocType.UNKNOWN:
            # No rules, no cleaning: nothing is read, and nothing will be sent to an LLM.
            return Result(
                document_id, DocType.UNKNOWN, Sensitivity.RESTRICTED, {}, not_read, trace=trace
            )
        handler = services.handlers[found_type]

        with self._step(trace, "rules") as record:
            fields = handler.extract(doc)
            record["found"] = sum(field.value is not None for field in fields.values())
            record["missing"] = len(fields) - record["found"]

        with self._step(trace, "check") as record:
            issues = handler.check(fields)
            if looks_like_instructions(doc.text, services.settings.config_folder / "languages"):
                # Seen here, in the document itself, so the rules' results stand and the gateway
                # sends nothing. The warning has no field: it is about the whole document.
                issues.append(Issue("possible_injection", ()))
            fields = after_checks(fields, issues)
            missing = [name for name in gaps(fields, handler) if fields[name].value is None]
            record["issues"] = len(issues)

        with self._step(trace, "clean") as record:
            # `search` neutralises the text, so that what a document prints as a token is never
            # one of ours, and `clean` accepts only what `search` made from this very text.
            text = doc.text
            language = doc.pages[0].language if doc.pages else "en"
            allowed = allowed_of(fields)
            searched = search(services.finder, text, language, known_of(fields), allowed)
            found = searched.findings
            kinds = {f.kind for f in found} | kinds_of(fields)
            level = max(
                handler.base_sensitivity,
                decide_sensitivity(found_type, kinds, handler.base_sensitivity),
            )
            book = TokenBook(document_id)
            shown = self._shown(book, fields, level, language, allowed)
            record["tokens"] = sum(1 for field in shown.values() if field.token)
            clean_text, problems = None, []
            try:
                clean_text = clean(text, searched, book, services.rules, level, allowed)
            except DetectionUnavailable:
                # A detector is missing, so the text was not fully searched. Nothing is made
                # from it: no CleanText, so nothing can be sent to an LLM.
                record["pii_detection"] = "unavailable"
                problems.append(Issue("pii_detection_unavailable", ()))
            record["hidden"] = dict(Counter(str(f.kind) for f in found))
            services.vault.save(book, level)
            services.documents.set_id_fingerprints(
                document_id,
                id_fingerprints(services.settings.fingerprint_key, book.originals()),
            )

        warnings = [*not_read, *issues, *problems]
        errors = [Issue("required_field_missing", tuple(missing))] if missing else []
        return Result(document_id, found_type, level, shown, warnings, errors, trace, clean_text)

    def _shown(
        self,
        book: TokenBook,
        fields: dict[str, Field],
        level: Sensitivity,
        language: str,
        allowed: frozenset[str],
    ):
        """Each field with a kind becomes what the rules for its kind and level say: a token, a
        mask or nothing. The real values reach the vault when the book is saved. A free-text field
        (a boundary) keeps its words, with what is personal inside it hidden the same way."""
        services = self.services
        rules, shown = services.rules, {}
        known = known_of(fields)
        for name, field in fields.items():
            token, value, review = None, json_value(field.value), field.needs_review
            if field.kind is not None and field.value is not None:
                original = as_text(field.value)
                token = book.token_for(field.kind, original)
                how = rules.rule(field.kind, level).output
                value = {"token": token, "mask": rules.mask(field.kind, original), "remove": None}[
                    how
                ]
            elif field.free_text and isinstance(field.value, str):
                searched = search(services.finder, field.value, language, known, allowed)
                value = hide_inside(field.value, searched, book, rules, level)
                # A detector that was not running may have missed a name: a person looks.
                review = review or not searched.ready
            shown[name] = Shown(value, field.confidence, field.source.value, review, token)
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
