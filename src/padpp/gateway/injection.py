"""Spots text in a document that reads as an order to an AI, before anything is sent.

The phrases are in config/languages/ (`injection_phrases`), not here. A phrase counts when its
words appear in a row, whatever the case, spacing or punctuation, and with invisible characters
taken out: a phrase in capitals, split over two lines, or with a zero-width space inside a word
still counts.

This is one guard of several and the weakest: a new wording gets past it. The others hold
anyway. The LLM has no tools, the document is marked as data in the prompt, and an answer is
kept only if it is in the text.
"""

import unicodedata
from pathlib import Path

from padpp.languages import available_languages, get_language


def looks_like_instructions(text: str, languages: Path | None = None) -> bool:
    """True if the text holds a phrase of any language file in the folder (None is the folder
    beside the code)."""
    words = f" {_plain(text)} "
    return any(f" {phrase} " in words for phrase in _phrases(languages))


def _phrases(languages: Path | None) -> set[str]:
    found = set()
    for code in available_languages(languages):
        found |= {_plain(phrase) for phrase in get_language(code, languages).injection_phrases}
    return {phrase for phrase in found if phrase}


def _plain(text: str) -> str:
    """Lower case, invisible characters gone, and every run of other signs one space.

    Letters, marks and digits stay: the vowel signs of Indian scripts are marks.
    """
    text = unicodedata.normalize("NFKC", text).casefold()
    kept = []
    for char in text:
        group = unicodedata.category(char)
        if group == "Cf":
            continue  # zero-width spaces, soft hyphens: not seen, so not a break
        kept.append(char if group[0] in "LMN" else " ")
    return " ".join("".join(kept).split())
