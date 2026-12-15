"""Words that are never a person's name on our documents.

The name models tag some ordinary words as people: "Vendor" and "Purchaser" in a deed, the board
"BESCOM" on a bill, "Governor of Karnataka" in a notice. Such a word is hidden where the model
found it and printed again elsewhere, so the gateway's last scan sees a hidden "person" in the
prompt and blocks it. A model's person is therefore dropped when every word of it is one of
these: the language file's `not_name_words`, a state, or a word of a board's name. A finding
with any other word ("Vendor Ramesh") is kept, and so is anything another layer found.
"""

import unicodedata
from pathlib import Path

import yaml

from padpp.languages import get_language


def words_of(phrase: str) -> list[str]:
    """The words of a phrase in lower case: runs of letters and marks (the vowel signs of Tamil
    and Hindi are marks, and a word must not be cut at them)."""
    folded = unicodedata.normalize("NFKC", phrase).casefold()
    return "".join(c if unicodedata.category(c)[0] in "LM" else " " for c in folded).split()


def board_words(boards: Path) -> frozenset[str]:
    """Every word of each board's name and of the phrases that recognise it. Only these two keys
    are read: the bill's handler checks the rest of each file."""
    words: set[str] = set()
    for path in sorted(boards.glob("*.yaml")) if boards.is_dir() else ():
        try:
            data = yaml.safe_load(path.read_text("utf-8")) or {}
            phrases = [str(data.get("board_name") or ""), *map(str, data.get("recognise") or [])]
        except (yaml.YAMLError, UnicodeDecodeError, TypeError, AttributeError):
            raise ValueError("a board file is not valid") from None
        for phrase in phrases:
            words.update(words_of(phrase))
    return frozenset(words)


class NotNames:
    def __init__(self, languages: Path | None = None, boards: frozenset[str] = frozenset()):
        self._languages = languages
        self._boards = boards
        self._by_language: dict[str, frozenset[str]] = {}

    def only_these(self, phrase: str, language: str) -> bool:
        """True if the phrase has words and every one of them is never a name."""
        found = words_of(phrase)
        return bool(found) and all(word in self._words(language) for word in found)

    def _words(self, language: str) -> frozenset[str]:
        if language not in self._by_language:
            words = get_language(language, self._languages)
            states = {word for state in words.states for word in words_of(state)}
            self._by_language[language] = words.not_name_words | states | self._boards
        return self._by_language[language]
