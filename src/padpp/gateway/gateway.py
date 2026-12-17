"""The one place an LLM is asked. It blocks when unsure ("fail closed").

`ask` takes these steps, in this order, and any one of them can stop the call:

1. The text must be clean text that the cleaning code in privacy/ made. Anything else, a plain
   string above all, is refused with TypeError: that is a bug in the caller, not a document.
2. The policy (config/policy.yaml) says which zone may see a document at this level, and
   whether the text may be raw. No allowed zone with a provider: blocked_policy.
3. Text that reads as an order to an AI: blocked_injection.
4. The finished prompt is built and scanned. Anything personal in it: blocked_scan.
5. The provider is asked, with a time limit. A reply out of shape is asked for again, and a
   provider that cannot be reached is tried again after a growing wait: three tries in all, then
   invalid_reply or unavailable. Never another zone instead.
6. Each answer must be in the text that was sent, or it is dropped. A summary cannot be checked
   that way, so it is dropped if it holds anything shaped like an ID. A type (the classify task)
   must be one of the fixed list, exactly, and so must a confirm answer (yes, no or unsure). A
   discover reply (a document of no known type) keeps
   only fields whose names are plain and whose values are in the text, and a kind of at most four
   words that are in the text too.

Every try, and every block, is recorded by the audit. When the outcome is not ok, the caller
keeps the rules' results: the service still answers, with less filled in.
"""

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal

from padpp.doctypes.base import FieldSpec
from padpp.gateway.audit import Audit, Call
from padpp.gateway.grounding import is_grounded
from padpp.gateway.injection import looks_like_instructions
from padpp.gateway.policy import ZONES, Decision, Policy
from padpp.gateway.prompts import (
    ANSWERS,
    DESCRIBED,
    MAX_FIELDS,
    MAX_KIND,
    MAX_NAME,
    MAX_VALUE,
    TYPES,
    build_prompt,
    discover_schema,
    schema_for,
)
from padpp.gateway.providers.base import LlmProvider
from padpp.gateway.scan import id_shape_hits, scan_prompt
from padpp.logs import log_event
from padpp.models import Sensitivity
from padpp.privacy.clean_text import CleanText, is_genuine

TRIES = 3
FIRST_WAIT = 1.0  # seconds before the second try; twice that before the third
TIME_LIMIT = 60.0  # seconds one answer may take. A local model on a laptop is slow.
TASKS = ("fill", "summary", "classify", "discover", "confirm")
# A field name a model made up: lowercase words and digits joined by underscores. It reaches the
# result's keys, the logs and a screen, so nothing else is let through.
NAME = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
# A document's kind: plain words only, no digits or marks that could carry a number or a tag.
KIND = re.compile(r"[a-z]+(?:[ -][a-z]+){0,3}")
# What a connector raises when its model cannot be reached. Anything else (a wrong key, say)
# would only fail again, so it is not retried.
TRY_AGAIN = (ConnectionError, TimeoutError)


class Outcome(StrEnum):
    ok = "ok"
    not_found = "not_found"
    blocked_policy = "blocked_policy"
    blocked_scan = "blocked_scan"
    blocked_injection = "blocked_injection"
    invalid_reply = "invalid_reply"
    unavailable = "unavailable"


@dataclass(frozen=True)
class GapRequest:
    document_id: str
    sensitivity: Sensitivity
    fields: tuple[FieldSpec, ...]
    text: CleanText
    task: Literal["fill", "summary", "classify", "discover", "confirm"] = "fill"
    about: str | None = None  # confirm only: the type the document was taken to be


@dataclass(frozen=True)
class GapAnswer:
    """The answers kept, by field (a field with none is left out), and what happened. `policy`
    names the rule used, as in `confidential_cleaned_text`, for the document's trace."""

    values: dict[str, str]
    outcome: Outcome
    provider: str | None
    zone: str | None
    policy: str
    kind: str | None = None  # a discover reply's kind of document, when it passed its checks


class LlmGateway:
    def __init__(
        self,
        policy: Policy,
        providers: Iterable[LlmProvider],
        audit: Audit,
        *,
        sleep: Callable[[float], None] = time.sleep,
        languages: Path | None = None,
    ):
        """`providers` are found by their own `zone`, one per zone. `sleep` waits between tries
        (a test passes one that only writes the wait down). `languages` is the folder of
        language files that hold the phrases of hidden instructions."""
        self._policy = policy
        self._providers: dict[str, LlmProvider] = {}
        for provider in providers:
            if provider.zone not in ZONES:
                raise ValueError("a provider's zone must be local or external")
            if provider.zone in self._providers:
                raise ValueError("only one provider may be set up for each zone")
            self._providers[provider.zone] = provider
        self._audit = audit
        self._sleep = sleep
        self._languages = languages

    def ask(self, request: GapRequest) -> GapAnswer:
        text = request.text
        if not (isinstance(text, CleanText) and is_genuine(text)):
            raise TypeError("the gateway takes only clean text made by privacy/")
        if request.task not in TASKS or not request.fields:
            raise ValueError("a request needs a known task and fields")
        if (request.task == "confirm") != (request.about in DESCRIBED):
            raise ValueError("a confirm request, and only one, names one of the types")
        started = time.monotonic()
        decision = self._policy.decide(request.sensitivity, text.confirmed_public, self._providers)
        if decision.zone is None:
            return self._blocked(request, decision, None, Outcome.blocked_policy, started)
        provider = self._providers[decision.zone]
        if looks_like_instructions(text.text, self._languages):
            return self._blocked(request, decision, provider, Outcome.blocked_injection, started)
        prompt = build_prompt(request.task, request.fields, text.text, request.about)
        schema = discover_schema() if request.task == "discover" else schema_for(request.fields)
        # The schema goes to the provider too, so it is scanned with the prompt.
        hits = scan_prompt(f"{prompt}\n{json.dumps(schema, ensure_ascii=False)}", text)
        if hits:
            # Why, without what: the check and the kind only, never a value, so a blocked
            # document can be looked into from the log alone.
            for found in sorted({f"{hit.reason}:{hit.kind}" for hit in hits}):
                log_event(
                    "llm_scan_blocked",
                    "warning",
                    document_id=request.document_id,
                    step=request.task,
                    error=found,
                )
            return self._blocked(request, decision, provider, Outcome.blocked_scan, started)
        return self._send(request, decision, provider, prompt, schema)

    def _send(self, request, decision: Decision, provider, prompt: str, schema: dict) -> GapAnswer:
        digest = hashlib.sha256(prompt.encode("utf-8", "surrogatepass")).hexdigest()
        wait, failed = FIRST_WAIT, Outcome.unavailable
        for attempt in range(1, TRIES + 1):
            began = time.monotonic()
            try:
                reply = provider.complete(prompt, schema, TIME_LIMIT)
            except Exception as error:  # noqa: BLE001 - its message may quote the prompt: not kept
                self._record(request, decision, provider, digest, Outcome.unavailable, began)
                failed = Outcome.unavailable
                if not isinstance(error, TRY_AGAIN):
                    break
                if attempt < TRIES:
                    self._sleep(wait)
                    wait *= 2
                continue
            usage = (_count(reply.input_tokens), _count(reply.output_tokens))
            if request.task == "discover":
                return self._discovered(request, decision, provider, digest, began, usage, reply)
            values = _read(reply.text, request.fields)
            if values is None:
                self._record(
                    request, decision, provider, digest, Outcome.invalid_reply, began, usage
                )
                failed = Outcome.invalid_reply
                continue
            kept = {name: value for name, value in values.items() if _checked(value, request)}
            outcome = Outcome.ok if kept else Outcome.not_found
            self._record(request, decision, provider, digest, outcome, began, usage)
            return GapAnswer(kept, outcome, provider.name, provider.zone, decision.name)
        return GapAnswer({}, failed, provider.name, provider.zone, decision.name)

    def _discovered(self, request, decision, provider, digest, began, usage, reply) -> GapAnswer:
        """A discover reply out of shape is not asked for again: a model that cannot keep to it
        once is not trusted to name a document's fields."""
        read = _read_discover(reply.text)
        if read is None:
            self._record(request, decision, provider, digest, Outcome.invalid_reply, began, usage)
            return GapAnswer({}, Outcome.invalid_reply, provider.name, provider.zone, decision.name)
        kind, fields = read
        # A kind is shown as it is, so it must be the document's own words, not the model's.
        kind = kind if kind is not None and is_grounded(kind, request.text) else None
        kept = {}
        for name, value in fields:
            if name not in kept and len(kept) < MAX_FIELDS and is_grounded(value, request.text):
                kept[name] = value
        # Without a kind nothing is kept: fields of a document nobody can name are not shown.
        outcome = Outcome.ok if kind else Outcome.not_found
        kept = kept if kind else {}
        self._record(request, decision, provider, digest, outcome, began, usage)
        return GapAnswer(kept, outcome, provider.name, provider.zone, decision.name, kind)

    def _blocked(
        self, request, decision: Decision, provider, outcome: Outcome, started
    ) -> GapAnswer:
        """Nothing was sent, so there is no prompt hash and no token count."""
        self._record(request, decision, provider, None, outcome, started)
        name, zone = (provider.name, provider.zone) if provider else (None, None)
        return GapAnswer({}, outcome, name, zone, decision.name)

    def _record(self, request, decision, provider, digest, outcome, began, usage=(0, 0)) -> None:
        self._audit.record(
            Call(
                document_id=request.document_id,
                model=provider.name if provider else None,
                zone=provider.zone if provider else None,
                policy=decision.name,
                prompt_hash=digest,
                input_tokens=usage[0],
                output_tokens=usage[1],
                ms=int((time.monotonic() - began) * 1000),
                outcome=outcome,
            )
        )


def _read(reply: object, fields: tuple[FieldSpec, ...]) -> dict[str, str] | None:
    """The answers in a reply of the right shape: a JSON object with exactly the fields asked
    for, each text or null. Null and empty answers are left out. None if the shape is wrong."""
    try:
        data = json.loads(reply)  # type: ignore[arg-type]
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {field.name for field in fields}:
        return None
    if any(value is not None and not isinstance(value, str) for value in data.values()):
        return None
    return {name: value for name, value in data.items() if value is not None and value.strip()}


def _read_discover(reply: object) -> tuple[str | None, list[tuple[str, str]]] | None:
    """The kind and the (name, value) pairs in a discover reply, or None if its shape is wrong.
    A pair with a name that is not plain, or a value too long, is dropped, not the whole reply."""
    try:
        data = json.loads(reply)  # type: ignore[arg-type]
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {"kind", "fields"}:
        return None
    kind, fields = data["kind"], data["fields"] or []
    if not (kind is None or isinstance(kind, str)) or not isinstance(fields, list):
        return None
    if kind is not None:
        kind = " ".join(kind.casefold().split())
        kind = kind if len(kind) <= MAX_KIND and KIND.fullmatch(kind) else None
    pairs = []
    for item in fields:
        if not (isinstance(item, dict) and set(item) == {"name", "value"}):
            return None
        name, value = item["name"], item["value"]
        if not (isinstance(name, str) and isinstance(value, str)):
            return None
        if len(name) <= MAX_NAME and NAME.fullmatch(name) and 0 < len(value) <= MAX_VALUE:
            pairs.append((name, value))
    return kind, pairs


def _checked(value: str, request: GapRequest) -> bool:
    if request.task == "summary":
        return not id_shape_hits(value)
    if request.task == "classify":
        # A type is never in the text, so it is checked against the list instead.
        return value in TYPES
    if request.task == "confirm":
        return value in ANSWERS
    return is_grounded(value, request.text)


def _count(tokens: object) -> int:
    """A token count for the audit. A connector that reports something odd counts as 0."""
    return tokens if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0 else 0
