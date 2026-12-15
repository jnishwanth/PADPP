"""A law cited by its number and year: "Central Act 16 of 1908", "Stamp Act No. 34 of 1957".

Chitragupta tags "16 of 1908" as a number. Hidden, it turns a circular's summary into "Central
Act <NUMBER_1>" and stops the circular going out as written. A model's number of this shape,
right after a citation word (`citations` in the language file), is let go. The same shape with
no such word before it, or found by another layer, is still hidden.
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
        """True if text[start:end] is "<number> <join> <year>" right after a citation word."""
        patterns = self._patterns(language)
        if patterns is None:
            return False
        shape, before = patterns
        return bool(
            shape.fullmatch(text, start, end) and before.search(text[max(0, start - REACH) : start])
        )

    def _patterns(self, language: str) -> tuple[re.Pattern, re.Pattern] | None:
        if language not in self._by_language:
            words = get_language(language, self._languages).citations
            cite, number, join = (
                words.get(key, frozenset()) for key in ("before", "number", "join")
            )
            if not (cite and join):
                self._by_language[language] = None
            else:
                shape = re.compile(rf"\d{{1,4}}\s+(?:{_any(join)})\s+\d{{4}}", re.IGNORECASE)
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
