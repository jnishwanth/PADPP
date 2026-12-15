"""The words of a deed, read from the language file, and the small helpers that turn them into
patterns. No label is written in the code: a deed worded another way needs a word added in
config/languages/, nothing more."""

import re

from padpp.languages import Language

# "Rs. 23,02,000/-", "₹ 12,34,567.00" or "INR 5,000": a sum with its currency mark. The mark is
# required, so a year or a plot number is never taken for money.
MONEY = re.compile(r"(?:₹|rs\.?|inr)\s*\d[\d,]*(?:\.\d+)?(?:\s*/[-=])?", re.IGNORECASE)


def labels(language: Language, name: str) -> list[str]:
    """The words listed under `name` for deeds, longest first so that "Stamp Duty paid" is tried
    before "Stamp Duty"."""
    found = language.labels.get("sale_deed", {}).get(name, [])
    return sorted((str(word) for word in found), key=len, reverse=True)


def flex(label: str) -> str:
    """A pattern for a label that ignores case (set by the caller), and tolerates what a
    reader changes: a missing space, a space for a hyphen, a dropped full stop.

    "Sub-Registrar Office" matches "Sub Registrar Office" and "SUB-REGISTRAR OFFICE".
    """
    pieces = [
        re.escape(word.rstrip(".")) + (r"\.?" if word.endswith(".") else "")
        for word in re.split(r"[\s\-]+", label.strip())
        if word
    ]
    return r"[\s\-]*".join(pieces)


def any_of(words: list[str], edge: bool = True) -> re.Pattern:
    """One pattern for any of the labels, whole words only when `edge` is set."""
    body = "|".join(flex(word) for word in words)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)" if edge else f"(?:{body})", re.IGNORECASE)


def plain(text: str) -> str:
    """Lower case, with every run of anything that is not a letter or digit one space. A line of
    capitals, a quote mark or a colon then makes no difference to what a line says."""
    return " ".join("".join(c if c.isalnum() else " " for c in text.casefold()).split())


def squeeze(text: str) -> str:
    """The text with every run of white space one space."""
    return " ".join(text.split())
