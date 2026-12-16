"""A law cited by its number and year: "Central Act 16 of 1908", "Stamp Act No. 34 of 1957".

Chitragupta tags "16 of 1908" as a number, or "16" and "1908" apart when a line breaks before
the number. Hidden, it turns a circular's summary into "Central Act <NUMBER_1>" and stops the
circular going out as written. A model's number that is the whole of this shape, or one of its
two numbers, right after a citation word (`citations` in the language file), is let go. The
same shape with no such word before it, or found by another layer, is still hidden.
"""

import re
from pathlib import Path

from padpp.languages import get_language

REACH = 25  # characters before the number that may hold the citation word


class Citations:
    def __init__(self, languages: Path | None = None):
        self._languages = languages
        self._by_language: dict[str, tuple[re.Pattern, re.Pattern] | None] = {}

    def cited(self, text: str, start: int, end: int, language: str) -> bool:
        """True if text[start:end] is "<number> <join> <year>" right after a citation word, or
        is the number or the year of one, on its own."""
        patterns = self._patterns(language)
        if patterns is None:
            return False
        shape, before = patterns
        for found in shape.finditer(text, max(0, start - REACH), min(len(text), end + REACH)):
            holds = found.start() <= start and end <= found.end()
            if holds and before.search(text[max(0, found.start() - REACH) : found.start()]):
                return True
        return False

    def _patterns(self, language: str) -> tuple[re.Pattern, re.Pattern] | None:
        if language not in self._by_language:
            words = get_language(language, self._languages).citations
            cite, number, join = (
                words.get(key, frozenset()) for key in ("before", "number", "join")
            )
            if not (cite and join):
                self._by_language[language] = None
            else:
                shape = re.compile(
                    rf"(?<!\d)\d{{1,4}}\s+(?:{_any(join)})\s+\d{{4}}(?!\d)", re.IGNORECASE
                )
                numbered = rf"(?:[\s.,]+(?:{_any(number)})\.?)?" if number else ""
                before = re.compile(
                    rf"(?<![^\W_])(?:{_any(cite)}){numbered}[\s.,:]*$", re.IGNORECASE
                )
                self._by_language[language] = (shape, before)
        return self._by_language[language]


def _any(words: frozenset[str]) -> str:
    return "|".join(
        re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True)
    )
