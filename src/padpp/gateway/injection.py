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
    beside the code), or a word that mixes Latin letters with Cyrillic or Greek ones.

    An invisible character may hide inside a word or stand for the space between two words, so
    the phrases are looked for both with it taken out and with it read as a space.
    """
    if _mixes_scripts(text):
        return True
    phrases = _phrases(languages)
    for invisible in ("", " "):
        words = f" {_plain(text, invisible)} "
        if any(f" {phrase} " in words for phrase in phrases):
            return True
    return False


def _mixes_scripts(text: str) -> bool:
    """True for a word with Latin letters and Cyrillic or Greek ones, such as an English word
    written with a Cyrillic o. No word of an Indian bill, deed or notice is written so, and a phrase
    spelled with look-alike letters would not match a phrase in the list."""
    for word in _plain(text, "").split():
        scripts = {unicodedata.name(char, "").split(" ")[0] for char in word if char.isalpha()}
        if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK"}:
            return True
    return False


def _phrases(languages: Path | None) -> set[str]:
    found = set()
    for code in available_languages(languages):
        found |= {_plain(phrase, "") for phrase in get_language(code, languages).injection_phrases}
    return {phrase for phrase in found if phrase}


def _plain(text: str, invisible: str) -> str:
    """Lower case, invisible characters made `invisible`, and every run of other signs one space.

    Letters, marks and digits stay: the vowel signs of Indian scripts are marks.
    """
    text = unicodedata.normalize("NFKC", text).casefold()
    kept = []
    for char in text:
        group = unicodedata.category(char)
        if group == "Cf":
            kept.append(invisible)  # zero-width spaces, soft hyphens: not seen
            continue
        kept.append(char if group[0] in "LMN" else " ")
    return " ".join("".join(kept).split())
