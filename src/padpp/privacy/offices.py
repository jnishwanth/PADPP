"""The address of a government office, which a public notice prints as who issued it.

GLiNER tags "Karnataka Government Secretariat, Multi-storied Building, Bangalore" as an address.
An address counts as personal, so a circular with nothing personal in it could never be PUBLIC.
In a document whose type says office addresses in it are public (a notice), a model's address
that names an office (`office_words` in the language file) is let go. A home address rarely
holds those words, and anything another layer found is kept.
"""

from pathlib import Path

from padpp.languages import get_language
from padpp.privacy.not_names import words_of


class Offices:
    def __init__(self, languages: Path | None = None):
        self._languages = languages
        self._by_language: dict[str, list[str]] = {}

    def named_in(self, address: str, language: str) -> bool:
        """True if the address holds an office word or phrase, as whole words."""
        words = f" {' '.join(words_of(address))} "
        return any(f" {office} " in words for office in self._offices(language))

    def _offices(self, language: str) -> list[str]:
        if language not in self._by_language:
            offices = get_language(language, self._languages).office_words
            self._by_language[language] = [" ".join(words_of(office)) for office in offices]
        return self._by_language[language]
