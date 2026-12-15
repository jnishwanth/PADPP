"""Words that are never a person's name on our documents.

The name models tag some ordinary words as people: "Vendor" and "Purchaser" in a deed, the board
"BESCOM" on a bill, "Governor of Karnataka" in a notice. Such a word is hidden where the model
found it and printed again elsewhere, so the gateway's last scan sees a hidden "person" in the
prompt and blocks it. The model also takes a label into a name ("Owner Nagarathna Shetty"),
and the part "owner" then matches the field name owner_name in the prompt.

So these words are cut off both ends of a model's person: the language file's `not_name_words`,
a state, or a word of a board's name. "Owner Nagarathna Shetty" becomes "Nagarathna Shetty", and
a person with nothing else left ("Governor of Karnataka") is dropped. A digit is never cut off:
the cut stops before one. Anything another layer found is left as it is.
"""

import unicodedata
from pathlib import Path

import yaml

from padpp.languages import get_language


def _word_spans(phrase: str) -> list[tuple[int, int]]:
    """Where each word of the phrase starts and ends: runs of letters and marks."""
    spans, start = [], None
    for at, c in enumerate(phrase + " "):
        letter = unicodedata.category(c)[0] in "LM"
        if letter and start is None:
            start = at
        elif not letter and start is not None:
            spans.append((start, at))
            start = None
    return spans


def _has_digit(words: str) -> bool:
    return any(c.isdigit() for c in words)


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

    def trim(self, phrase: str, language: str) -> tuple[int, int] | None:
        """Where the phrase starts and ends once these words are cut off both ends, or None if
        nothing is left. A phrase with no words is kept whole."""
        words = self._words(language)
        spans = _word_spans(phrase)
        if not spans:
            return 0, len(phrase)

        def never_a_name(span: tuple[int, int]) -> bool:
            return unicodedata.normalize("NFKC", phrase[span[0] : span[1]]).casefold() in words

        start, end = 0, len(phrase)
        while spans and never_a_name(spans[0]) and not _has_digit(phrase[start : spans[0][0]]):
            start = spans.pop(0)[1]
        while spans and never_a_name(spans[-1]) and not _has_digit(phrase[spans[-1][1] : end]):
            end = spans.pop()[0]
        if not spans:
            return (start, end) if _has_digit(phrase[start:end]) else None
        # Up to the first and last word left, unless a digit sits before or after them.
        if not _has_digit(phrase[start : spans[0][0]]):
            start = spans[0][0]
        if not _has_digit(phrase[spans[-1][1] : end]):
            end = spans[-1][1]
        return start, end

    def _words(self, language: str) -> frozenset[str]:
        if language not in self._by_language:
            words = get_language(language, self._languages)
            states = {word for state in words.states for word in words_of(state)}
            self._by_language[language] = words.not_name_words | states | self._boards
        return self._by_language[language]
