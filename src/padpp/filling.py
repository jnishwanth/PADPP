"""How an LLM's answers join the rules' results.

The gateway has already dropped any answer that is not in the text the LLM was sent. Two more
rules apply here, because only here is it known what each field is:

1. Tokens. A personal field (one with a kind) is always hidden in what the LLM sees, so its only
   possible answer is one token of its own kind, such as <PERSON_1>, which stands for the value
   the cleaning hid. Any other answer to it is a mask, a part of a value or a guess, and is
   dropped. A field with no kind is shown as it is in the result, so an answer to it that holds a
   token is dropped: the value behind the token would be shown in plain.
2. The sums. An answer becomes the field's value only if, with it, the field passes every check
   it is part of (units = current - previous, the charges add up to the total, and so on). A rule
   value that failed a check is replaced only by an answer that makes the check pass. When the
   check cannot run, because a value it needs is missing, the answer is taken.

An answer is trusted at most 0.7 (LLM_CAP) and always asks for a person's look.
"""

import re
import unicodedata

from padpp.confidence import WARNINGS, base_confidence
from padpp.doctypes.base import FieldSpec
from padpp.models import Field, Source
from padpp.privacy.clean_text import CleanText

_TOKEN = re.compile(r"<[A-Za-z][A-Za-z_]*_\d+>")


def resolve_tokens(
    answers: dict[str, str], specs: dict[str, FieldSpec], text: CleanText
) -> dict[str, str]:
    """The answers that may stand, with a personal field's token swapped for the value behind it.
    The value stays in memory: it is hidden again, by its token, before anything is shown."""
    resolved = {}
    for name, answer in answers.items():
        spec = specs[name]
        # Full-width brackets and the like are read as plain ones, so they cannot hide a token.
        plain = unicodedata.normalize("NFKC", answer).strip()
        tokens = _TOKEN.findall(plain)
        if spec.kind is None:
            if not tokens:
                resolved[name] = answer
            continue
        hidden = text.originals.get(plain)
        if tokens == [plain] and hidden is not None and hidden[0] == spec.kind:
            resolved[name] = hidden[1]
    return resolved


def merge_answers(
    fields: dict[str, Field],
    answers: dict[str, str],
    handler,
    source: Source,
    language: str = "en",
) -> dict[str, Field]:
    """The rules' fields (before their checks were counted) with the answers that pass. Each
    answer is read as its field's type (a date, an amount, a number); one that is not one is
    dropped. The fields passed in are not changed."""
    specs = {spec.name: spec for spec in handler.fields}
    merged = dict(fields)
    for name, answer in answers.items():
        value = specs[name].read(answer, language)
        if value is None or value == merged[name].value:
            continue
        answered = Field(
            value, base_confidence(source, 1.0), source, specs[name].kind, needs_review=True
        )
        trial = merged | {name: answered}
        if name not in _failing(handler, trial):
            merged[name] = answered
    return merged


def _failing(handler, fields: dict[str, Field]) -> set[str]:
    """The fields in a failed check. A check that only asks for a look does not count."""
    return {
        name
        for issue in handler.check(fields)
        if issue.code not in WARNINGS
        for name in issue.fields
    }


def filled(before: dict[str, Field], after: dict[str, Field]) -> list[str]:
    """The names of the fields whose value an answer gave."""
    return [name for name in after if after[name] is not before[name]]
