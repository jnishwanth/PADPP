"""Amounts written in words, such as "Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven"."""

import re
from functools import lru_cache

from padpp.languages import Language, get_language

_SEPARATORS = re.compile(r"[\s\-,.;:()]+")
# The "/-" that closes an amount on Indian documents: "Rupees Two Lakh Only /-".
_CLOSING_MARK = re.compile(r"\s*/[-=]\s*$")
_HUNDRED = 100


def words_to_number(text: str, language: str = "en") -> int | None:
    """The number the words stand for, or None if anything in them is not a number word."""
    lang = get_language(language)
    values: list[int] = []
    for token in _SEPARATORS.split(_CLOSING_MARK.sub("", text.casefold())):
        if not token or token in lang.filler_words:
            continue
        pieces = _split(token, lang)
        if pieces is None:
            return None
        values.extend(lang.number_words[piece] for piece in pieces if piece in lang.number_words)
    return _add_up(values)


def _split(token: str, lang: Language) -> list[str] | None:
    """Splits "fortyfive" into forty and five, using the file's words. OCR drops spaces."""
    return _split_known(token, _known_words(lang))


def _known_words(lang: Language) -> frozenset[str]:
    return frozenset(lang.number_words) | lang.filler_words


@lru_cache(maxsize=4096)
def _split_known(token: str, known: frozenset[str]) -> list[str] | None:
    # best[i] is the fewest pieces that spell token[:i]. Fewest pieces keeps "ten" whole.
    best: list[list[str] | None] = [[]] + [None] * len(token)
    for end in range(1, len(token) + 1):
        for start in range(end):
            before = best[start]
            if before is not None and token[start:end] in known:
                candidate = [*before, token[start:end]]
                if best[end] is None or len(candidate) < len(best[end]):
                    best[end] = candidate
    return best[len(token)]


def _add_up(values: list[int]) -> int | None:
    """Adds up groups the Indian way: each group of up to three hundreds is times its scale."""
    if not values:
        return None
    if 0 in values:
        return 0 if values == [0] else None
    total = 0
    group = 0  # hundreds already counted in the group being built
    small = 0  # the part under 100 in the group being built
    last_scale = None
    for value in values:
        if value < _HUNDRED:
            if small == 0:
                small = value
            elif small >= 20 and small % 10 == 0 and value < 10:
                small += value  # thirty then four
            else:
                return None
        elif value == _HUNDRED:
            if small == 0 or group:
                return None
            group, small = small * _HUNDRED, 0
        else:
            amount = group + small
            if amount == 0 or (last_scale is not None and value >= last_scale):
                return None
            total += amount * value
            group = small = 0
            last_scale = value
    return total + group + small
