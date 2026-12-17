"""Runs one document through the steps and records each in the trace.

read -> classify -> rules -> check -> clean -> llm. `clean` is where privacy happens: the text is
made safe against fake tokens, every detector looks through it, the level is decided from what
they find, and the fields and the whole text are cleaned. `llm` asks the gateway, with the
cleaned text only, for the required fields the rules missed or doubt (below 0.6), and only when
there are some: a bill the rules read well costs no LLM call. The answers join the rules'
results as filling.py says, and the checks run again. When the LLM is down, the rules' results
go out with the warning `llm_unavailable`. When the text could not be fully searched there is
no cleaned text, and so no LLM call.

An error inside a step leaves as `StepFailed`, which holds the step and the error's type and
nothing else. The error's own message may quote the document.
"""

import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace

from padpp.classify.classifier import classify
from padpp.confidence import after_checks, gaps
from padpp.filling import filled, merge_answers, resolve_tokens
from padpp.gateway.gateway import GapRequest, Outcome
from padpp.gateway.injection import looks_like_instructions
from padpp.generic import GENERIC, discover, may_try, not_what_it_seems
from padpp.languages import get_language
from padpp.models import DocType, Field, Issue, RawDocument, Sensitivity, Source
from padpp.privacy.clean_text import CleanText
from padpp.privacy.cleaner import DetectionUnavailable, clean
from padpp.privacy.crypto import KeyGone
from padpp.privacy.fields import allowed_of, as_text, kinds_of, known_of
from padpp.privacy.fingerprints import id_fingerprints
from padpp.privacy.inline import hide_inside
from padpp.privacy.searched import Searched, search
from padpp.privacy.sensitivity import decide_sensitivity
from padpp.privacy.tables import hide_found_columns, hide_in_table
from padpp.privacy.tokens import TokenBook
from padpp.readers.base import ReadError
from padpp.readers.document import read_document
from padpp.results import Result, Shown, json_value
from padpp.services import Services
from padpp.storage.files import OriginalGone
from padpp.suggest import suggest_type
from padpp.summary import write_summary


class StepFailed(Exception):
    """A step crashed. `step` is its name and `error` the name of the error's class."""

    def __init__(self, step: str, error: str):
        super().__init__(step)  # the message is the step only
        self.step = step
        self.error = error


@dataclass
class _Cleaned:
    """What the clean step made, which the steps after it read."""

    checked: dict[str, Field]  # the fields after their checks, with any hidden column emptied
    shown: dict[str, Shown]
    clean_text: CleanText | None
    problems: list[Issue]
    book: TokenBook
    searched: Searched
    level: Sensitivity
    language: str
    allowed: frozenset[str] | set[str]
    offices: bool


class Pipeline:
    def __init__(self, services: Services):
        self.services = services

    def process(self, document_id: str) -> Result:
        trace: list[dict] = []
        doc, not_read = self._read(document_id, trace)
        found_type, suggested = self._classify(document_id, doc, trace)
        if found_type == DocType.UNKNOWN:
            # No rules, no cleaning: nothing is read, and nothing will be sent to an LLM.
            return Result(
                document_id, DocType.UNKNOWN, Sensitivity.RESTRICTED, {}, not_read, trace=trace
            )
        if found_type == DocType.GENERIC:
            return self._generic(document_id, doc, not_read, trace)
        handler = self.services.handlers[found_type]
        fields = self._rules(handler, doc, trace)
        checked, issues, wanted, injected = self._check(handler, doc, fields, trace)
        cleaned = self._clean(
            document_id, found_type, handler, doc, checked, wanted, suggested, trace
        )
        checked, shown, problems = cleaned.checked, cleaned.shown, cleaned.problems

        if handler.summarises:
            # A notice's LLM call writes its summary. Its other fields are not filled by an LLM.
            with self._step(trace, "llm") as record:
                shown["summary"] = write_summary(
                    self.services,
                    handler,
                    document_id,
                    cleaned.level,
                    doc.text,
                    cleaned.searched,
                    cleaned.clean_text,
                    bool(cleaned.searched.findings),
                    shown["summary"],
                    record,
                )
        else:
            with self._step(trace, "llm") as record:
                refilled = self._fill(
                    document_id, handler, doc, fields, wanted, injected, cleaned, record
                )
                if refilled is not None:
                    checked, issues, shown = refilled

        missing = [name for name in gaps(checked, handler) if checked[name].value is None]
        if (
            missing
            and not suggested
            and not injected
            and cleaned.clean_text is not None
            and self.services.settings.local_llm_url is not None
        ):
            # The rules came up short: the local model may say it is another kind of document
            # (a gift deed has a sale deed's words). Read again as GENERIC, which is RESTRICTED.
            with self._step(trace, "confirm") as record:
                moved = not_what_it_seems(
                    self.services, document_id, doc, found_type, cleaned.searched, record
                )
            if moved:
                return self._generic(document_id, doc, not_read, trace)
        if suggested:
            # Read by the rules of a type a model chose: a person looks at every field.
            shown = {name: replace(field, needs_review=True) for name, field in shown.items()}
            problems.append(Issue("type_from_local_model", ()))
        warnings = [*not_read, *issues, *problems]
        errors = [Issue("required_field_missing", tuple(missing))] if missing else []
        return Result(
            document_id,
            found_type,
            cleaned.level,
            shown,
            warnings,
            errors,
            trace,
            cleaned.clean_text,
        )

    def _generic(self, document_id: str, doc: RawDocument, not_read, trace) -> Result:
        """A document of none of the types, named and read by the local model (generic.py). A
        clean of its own, at RESTRICTED, replaces any the pipeline made as another type: the
        vault and the fingerprints are saved again whole. No name means UNKNOWN."""
        fields = self._rules(GENERIC, doc, trace)
        checked, _issues, wanted, _injected = self._check(GENERIC, doc, fields, trace)
        cleaned = self._clean(
            document_id, DocType.GENERIC, GENERIC, doc, checked, wanted, True, trace
        )
        with self._step(trace, "llm") as record:
            checked = discover(self.services, document_id, doc, cleaned, record)
            if checked is not None:
                # New tokens were made for the values the cleaning had not hidden.
                shown = self._shown_all(cleaned, checked, doc)
                self._save(document_id, cleaned)
        if checked is None:
            # Nobody could say what it is: UNKNOWN and RESTRICTED, as with no model at all.
            warnings = [*not_read, *cleaned.problems]
            return Result(
                document_id, DocType.UNKNOWN, Sensitivity.RESTRICTED, {}, warnings, trace=trace
            )
        # Read by a model with no rules behind it: a person looks at every field.
        shown = {name: replace(field, needs_review=True) for name, field in shown.items()}
        warnings = [*not_read, *cleaned.problems, Issue("type_from_local_model", ())]
        return Result(
            document_id,
            DocType.GENERIC,
            Sensitivity.RESTRICTED,
            shown,
            warnings,
            [],
            trace,
            cleaned.clean_text,
        )

    # ---- the steps, in the order `process` runs them ----

    def _read(self, document_id: str, trace: list[dict]) -> tuple[RawDocument, list[Issue]]:
        """The document as read, and a warning if a scanned page gave no text."""
        services = self.services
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
        return doc, [Issue("page_not_read", ())] if unread else []

    def _classify(
        self, document_id: str, doc: RawDocument, trace: list[dict]
    ) -> tuple[DocType, bool]:
        """The type, and whether a local model suggested it (the keywords could not tell)."""
        with self._step(trace, "classify") as record:
            classified = classify(doc, self.services.handlers)
            record["document_type"] = str(classified.doc_type)
            record["confidence"] = classified.confidence
            if classified.doc_type != DocType.UNKNOWN:
                return classified.doc_type, False
            # The keywords could not type it: the local model may suggest a type (suggest.py).
            found_type = suggest_type(self.services, document_id, doc, record)
            if found_type == DocType.UNKNOWN and may_try(self.services, doc):
                # None of the types: the local model may still name it (generic.py).
                record["generic"] = True
                found_type = DocType.GENERIC
        return found_type, found_type != DocType.UNKNOWN

    def _rules(self, handler, doc: RawDocument, trace: list[dict]) -> dict[str, Field]:
        with self._step(trace, "rules") as record:
            fields = handler.extract(doc)
            record["found"] = sum(field.value is not None for field in fields.values())
            record["missing"] = len(fields) - record["found"]
        return fields

    def _check(self, handler, doc: RawDocument, fields: dict[str, Field], trace: list[dict]):
        """The fields after their checks, the issues, the gaps worth an LLM's look, and whether
        the document looks like it holds instructions."""
        with self._step(trace, "check") as record:
            issues = handler.check(fields)
            injected = looks_like_instructions(
                doc.text, self.services.settings.config_folder / "languages"
            )
            if injected:
                # Seen here, in the document itself, so the rules' results stand and the gateway
                # sends nothing. The warning has no field: it is about the whole document.
                issues.append(Issue("possible_injection", ()))
            checked = after_checks(fields, issues)
            wanted = gaps(checked, handler)
            record["issues"] = len(issues)
        return checked, issues, wanted, injected

    def _clean(self, document_id, found_type, handler, doc, checked, wanted, suggested, trace):
        """Where privacy happens: the search, the level, the fields as shown, the vault, and the
        cleaned text (None when a detector was missing, so that nothing can be sent)."""
        services = self.services
        with self._step(trace, "clean") as record:
            # `search` neutralises the text, so that what a document prints as a token is never
            # one of ours, and `clean` accepts only what `search` made from this very text.
            text = doc.text
            language = doc.pages[0].language if doc.pages else "en"
            # Dates and amounts the rules read, and the references a notice prints.
            allowed = allowed_of(checked) | handler.public_values(text)
            # A notice prints the address of the office that issued it, which is public.
            offices = handler.office_addresses_are_public
            searched = search(services.finder, text, language, known_of(checked), allowed, offices)
            found = searched.findings
            if doc.table is not None:
                # Columns of names under a plain heading are found by what the finder found in them.
                checked = hide_found_columns(checked, doc.table, doc.table_offset, found)
            kinds = {f.kind for f in found} | kinds_of(checked)
            # A hidden column raises the level, whatever its cells held.
            kinds |= handler.hidden_kinds(checked)
            level = max(
                handler.base_sensitivity,
                decide_sensitivity(found_type, kinds, handler.base_sensitivity),
            )
            if suggested:
                # A type the model chose never loosens the level: it stays the strictest.
                level = Sensitivity.RESTRICTED
            words = services.settings.config_folder / "languages"
            try:
                titles = get_language(language, words).titles
            except KeyError:  # a language with no file of words: English, as the detectors do
                titles = get_language("en", words).titles
            book = TokenBook(document_id, titles)
            cleaned = _Cleaned(
                checked, {}, None, [], book, searched, level, language, allowed, offices
            )
            cleaned.shown = self._shown_all(cleaned, checked, doc)
            record["tokens"] = sum(1 for field in cleaned.shown.values() if field.token)
            # Only the parts of the text that can hold the missing values go to an LLM.
            spans = handler.sections(doc, wanted) if wanted else None
            try:
                cleaned.clean_text = clean(
                    text, searched, book, services.rules, level, allowed, spans
                )
            except DetectionUnavailable:
                # A detector is missing, so the text was not fully searched. Nothing is made
                # from it: no CleanText, so nothing can be sent to an LLM.
                record["pii_detection"] = "unavailable"
                cleaned.problems.append(Issue("pii_detection_unavailable", ()))
            if doc.table is not None and doc.table.truncated:
                cleaned.problems.append(Issue("rows_limited", ("rows",)))
            if doc.table is not None and doc.table.other_sheets_ignored:
                cleaned.problems.append(Issue("other_sheets_ignored", ()))
            record["hidden"] = dict(Counter(str(f.kind) for f in found))
            self._save(document_id, cleaned)
        return cleaned

    def _save(self, document_id: str, cleaned: _Cleaned) -> None:
        """The vault gets every value behind a token, and the document the fingerprints of its
        IDs. Saving again replaces both, so it is run again when new tokens are made."""
        services = self.services
        services.vault.save(cleaned.book, cleaned.level)
        services.documents.set_id_fingerprints(
            document_id,
            id_fingerprints(services.settings.fingerprint_key, cleaned.book.originals()),
        )

    def _fill(self, document_id, handler, doc, fields, wanted, injected, cleaned, record):
        """Asks the gateway for the gaps, with the cleaned text only. When an answer filled a
        field, the checked fields, the issues and the fields as shown, made again; else None."""
        record["used"] = False
        if not (wanted and handler.uses_llm):
            return None
        if cleaned.clean_text is None:
            record["skipped"] = "pii_detection_unavailable"
            return None
        if injected:
            # The gateway sees only the sections that can hold a gap, and the trap may be
            # outside them. The warning found in the whole document stops the call.
            record["skipped"] = "possible_injection"
            return None
        specs = {spec.name: spec for spec in handler.fields}
        answer = self.services.gateway.ask(
            GapRequest(
                document_id, cleaned.level, tuple(specs[n] for n in wanted), cleaned.clean_text
            )
        )
        # A blocked call sent nothing. Any other outcome means a model was sent the text.
        record["used"] = not answer.outcome.startswith("blocked")
        record["model"] = answer.provider
        record["policy"] = answer.policy
        record["outcome"] = str(answer.outcome)
        record["asked"] = wanted
        if answer.outcome == Outcome.unavailable:
            cleaned.problems.append(Issue("llm_unavailable", tuple(wanted)))
        source = Source.local_model if answer.zone == "local" else Source.llm
        answers = resolve_tokens(answer.values, specs, cleaned.clean_text)
        merged = merge_answers(fields, answers, handler, source, cleaned.language)
        record["filled"] = filled(fields, merged)
        if not record["filled"]:
            return None
        # The checks run again, from the rules' own confidence.
        issues = handler.check(merged)
        checked = after_checks(merged, issues)
        # A filled personal value is one the cleaning hid, so it has its token already, and
        # the vault holds it.
        return checked, issues, self._shown_all(cleaned, checked, doc)

    def _shown_all(self, cleaned: _Cleaned, fields: dict[str, Field], doc: RawDocument):
        """The fields as shown, and for a table also each cell the finder found something in."""
        c = cleaned
        shown = self._shown(c.book, fields, c.level, c.language, c.allowed, c.offices)
        if doc.table is not None:
            shown = hide_in_table(
                doc.table,
                doc.text,
                doc.table_offset,
                shown,
                c.searched,
                c.book,
                self.services.rules,
                c.level,
            )
        return shown

    def _shown(
        self,
        book: TokenBook,
        fields: dict[str, Field],
        level: Sensitivity,
        language: str,
        allowed: frozenset[str],
        offices: bool = False,
    ):
        """Each field with a kind becomes what the rules for its kind and level say: a token, a
        mask or nothing. The real values reach the vault when the book is saved. A free-text field
        (a boundary) keeps its words, with what is personal inside it hidden the same way. When the
        search was not complete and the level is CONFIDENTIAL or above, it is shown as null."""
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
                searched = search(services.finder, field.value, language, known, allowed, offices)
                if searched.ready or level < Sensitivity.CONFIDENTIAL:
                    value = hide_inside(field.value, searched, book, rules, level)
                else:
                    # A detector was not running, so a name with no title word before it would
                    # be missed. Where the text is personal, nothing of it is shown (a table's
                    # text is blanked in the same case), and the document carries the warning.
                    value = None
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
