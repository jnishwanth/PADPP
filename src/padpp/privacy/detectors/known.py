"""Values the rules already read, hidden wherever else they are printed.

A name is printed in capitals in one place and in full in another, with a line break inside it
or only its first word. Whatever the rules read, we look for all of it. This is the one layer
that needs no model, so it still works when the models are missing.
"""

import re

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank

# Fewer than this many letters and digits in a value or a part of a name, and it would match
# far too much: "5", "No", an initial.
MIN_VALUE = 4
# A number such as a plot number "13-J" or a survey number "45/2" is private and short. With a
# digit in it, and the strict word edges below, three characters are specific enough.
MIN_VALUE_WITH_DIGIT = 3
MIN_PART = 3
_WORD = re.compile(r"[^\W_]+")
# Between the words of a value: anything that is not a letter or digit, or nothing, since OCR
# loses spaces. Never another word.
_BETWEEN = r"[\W_]*"


def _pattern(words: list[str]) -> re.Pattern:
    body = _BETWEEN.join(re.escape(word) for word in words)
    # Not inside a longer word or number.
    return re.compile(rf"(?<![^\W_]){body}(?![^\W_])", re.IGNORECASE)


def _specific(kind: Kind, value: str, words: list[str]) -> bool:
    size = sum(map(len, words))
    if kind is not Kind.PERSON and any(c.isdigit() for c in value):
        return size >= MIN_VALUE_WITH_DIGIT
    return size >= MIN_VALUE


class KnownValues:
    name = "known"
    rank = Rank.KNOWN

    def __init__(self, known: list[tuple[Kind, str]]):
        self.patterns: list[tuple[Kind, re.Pattern]] = []
        for kind, value in known:
            words = _WORD.findall(value)
            if not _specific(kind, value, words):
                continue
            self.patterns.append((kind, _pattern(words)))
            if kind is Kind.PERSON:
                # A name is used by its parts too: "Murugan signed".
                self.patterns += [
                    (kind, _pattern([word]))
                    for word in dict.fromkeys(words)
                    if sum(c.isalpha() for c in word) >= MIN_PART
                ]

    def find(self, text: str, language: str) -> list[Finding]:
        found = [
            Finding(kind, match.start(), match.end(), Source.deterministic, 1.0)
            for kind, pattern in self.patterns
            for match in pattern.finditer(text)
        ]
        return sorted(found, key=lambda f: (f.start, -f.end))
