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


@lru_cache(maxsize=256)
def _split_known(token: str, known: frozenset[str]) -> list[str] | None:
    # best[i] is the fewest pieces that spell token[:i], kept as a chain of "which piece ended
    # here" so nothing is copied. Only the longest known word is looked back at, so the work
    # grows in step with the token's length, not its square. Fewest pieces keeps "ten" whole.
    longest = max(map(len, known), default=0)
    pieces = [0] + [-1] * len(token)  # pieces[i]: how many pieces spell token[:i], -1 if none
    last = [0] * (len(token) + 1)  # last[i]: where the final piece of token[:i] starts
    for end in range(1, len(token) + 1):
        for start in range(max(0, end - longest), end):
            if pieces[start] < 0 or token[start:end] not in known:
                continue
            if pieces[end] < 0 or pieces[start] + 1 < pieces[end]:
                pieces[end] = pieces[start] + 1
                last[end] = start
    if pieces[-1] < 0:
        return None
    result = []
    end = len(token)
    while end > 0:
        result.append(token[last[end] : end])
        end = last[end]
    return result[::-1]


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
