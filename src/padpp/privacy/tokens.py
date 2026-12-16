"""Gives each personal value in one document a token such as <PERSON_1>.

The same person written two ways gets the same token. Two different people never do. When
unsure, a value gets a new token: an extra token costs nothing, a wrong merge mixes up people.
"""

import re
import unicodedata

from padpp.models import Kind
from padpp.values.numbers import parse_amount


def _parts(value: str) -> list[str]:
    """Words of a name: lower case, split at spaces and punctuation, not at vowel signs.

    Tamil and Hindi letters carry combining marks, which `\\w` and `isalnum` treat as breaks,
    so the test is the Unicode category: letters (L), marks (M) and numbers (N) stay.
    """
    words, current = [], []
    for char in unicodedata.normalize("NFKC", value).casefold():
        if unicodedata.category(char)[0] in "LMN":
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def _same_person(a: list[str], b: list[str]) -> bool:
    """Same number of parts, each of one paired with a different part of the other.

    Two rules keep two people apart. Initials may stand for full words in one direction only
    (all of a's initials open into b's words, or all of b's into a's), so "S. Murugan" and
    "M. Senthil" cannot each lend the other an initial. And at least one full word must be
    exactly the same on both sides, so names that share only initials never merge.
    """
    if len(a) != len(b):
        return False
    return _pair_up(a, b, [False] * len(b), False) or _pair_up(b, a, [False] * len(a), False)


def _first_letters(parts: list[str]) -> str:
    return "".join(sorted(part[0] for part in parts))


def _opens_into(initial: str, word: str) -> bool:
    return len(initial) == 1 and word.startswith(initial)


def _pair_up(a: list[str], b: list[str], used: list[bool], shared_full_word: bool) -> bool:
    """A pairing in which a's initials open into b's words and a full word is shared."""
    if not a:
        return shared_full_word
    for i, part in enumerate(b):
        if used[i]:
            continue
        if a[0] == part:
            shares = shared_full_word or len(part) > 1
        elif _opens_into(a[0], part):
            shares = shared_full_word
        else:
            continue
        used[i] = True
        if _pair_up(a[1:], b, used, shares):
            return True
        used[i] = False
    return False


# Kinds that are one run of letters and digits, so spaces, dashes and slashes mean nothing.
_ID_LIKE = {
    Kind.AADHAAR,
    Kind.PAN,
    Kind.GSTIN,
    Kind.IFSC,
    Kind.PHONE,
    Kind.EMAIL,
    Kind.PINCODE,
    Kind.CONSUMER_NO,
    Kind.METER_NO,
    Kind.NUMBER,
    Kind.CODE,
}


_POINT_BETWEEN_DIGITS = re.compile(r"(?<=\d)\.(?=\d)")


def _key(kind: Kind, value: str) -> str:
    """What two spellings of one non-person value have in common. When unsure, they differ."""
    if kind == Kind.AMOUNT:
        amount = parse_amount(value)
        if amount is not None:
            # "1,000.00" and "1000" are one amount.
            return "number:" + format(amount.normalize(), "f")
    if kind == Kind.EXTENT:
        # "2-10" is 2 acres 10 guntas, "2.10" is two and a tenth acres: a point between
        # digits stays as a separator of its own (a "." no word can contain), so they differ.
        pieces = [" ".join(_parts(piece)) for piece in _POINT_BETWEEN_DIGITS.split(value)]
        return "text:" + (" . ".join(pieces) if any(pieces) else value.strip())
    parts = _parts(value)
    if kind in _ID_LIKE:
        return "text:" + ("".join(parts) or value.strip())
    # Survey numbers, plots, extents, addresses: "12/3" and "1/23" are different places, so
    # the breaks between groups of characters stay.
    # The prefixes keep the two kinds of key apart: an amount that could not be read, such as
    # "(1000)", must never get the same key as the readable amount 1000.
    return "text:" + (" ".join(parts) or value.strip())


class TokenBook:
    """The tokens of one document, and the real value behind each."""

    def __init__(self, document_id: str, titles: frozenset[str] = frozenset()):
        self.document_id = document_id
        # Words before a name that are not part of it ("Thiru"), from the language file.
        self._titles = titles
        self._counts: dict[Kind, int] = {}
        # token -> (kind, first spelling seen, every spelling seen as its comparable form)
        self._entries: dict[str, tuple[Kind, str, list[list[str]]]] = {}
        self._by_key: dict[tuple[Kind, str], str] = {}
        # Where to look for the person a new spelling may be. Two spellings of one person pair
        # up word by word, and a word is equal to the other or opens into it, so both have the
        # same first letters; and at least one full word is the same. So the tokens that can fit
        # are those with a spelling of the same first letters that has one of the new words.
        self._seen_with: dict[tuple[str, str], dict[str, None]] = {}
        # Person tokens that have no spelling to compare: every spelling fits them.
        self._wordless: dict[str, None] = {}

    def token_for(self, kind: Kind, value: str) -> str:
        if kind == Kind.PERSON:
            parts = _parts(value)
            if parts:
                return self._person(value, self._without_title(parts))
        key = (kind, _key(kind, value))
        if key in self._by_key:
            return self._by_key[key]
        token = self._new(kind, value, [])
        if kind == Kind.PERSON:
            self._wordless[token] = None
        self._by_key[key] = token
        return token

    def _without_title(self, parts: list[str]) -> list[str]:
        """The name without the titles before it. A name model may take "Thiru." into its person
        in one place and not in another, and the two spellings would then never match. A title
        is cut only while two or more words stay, so "Selvi Ammal", where Selvi is a name, is
        kept whole."""
        while len(parts) > 2 and parts[0] in self._titles:
            parts = parts[1:]
        return parts

    def _person(self, value: str, parts: list[str]) -> str:
        exact = (Kind.PERSON, " ".join(sorted(parts)))
        if exact in self._by_key:
            return self._by_key[exact]
        # A token fits only if the new spelling fits every spelling already under it, so
        # "Kumar M" cannot join "K M" once "Karthik M" is there too. Two fits means we can't
        # tell which person it is: a new token.
        letters = _first_letters(parts)
        near = dict.fromkeys(self._wordless)
        for word in {w for w in parts if len(w) > 1}:
            near |= self._seen_with.get((letters, word), {})
        fits = [
            token for token in near if all(_same_person(parts, s) for s in self._entries[token][2])
        ]
        if len(fits) == 1:
            token = fits[0]
            self._entries[token][2].append(parts)
        else:
            token = self._new(Kind.PERSON, value, [parts])
        self._remember(token, parts)
        self._by_key[exact] = token
        return token

    def _remember(self, token: str, parts: list[str]) -> None:
        letters = _first_letters(parts)
        for word in {w for w in parts if len(w) > 1}:
            self._seen_with.setdefault((letters, word), {})[token] = None

    def _new(self, kind: Kind, value: str, spellings: list[list[str]]) -> str:
        number = self._counts.get(kind, 0) + 1
        self._counts[kind] = number
        token = f"<{kind.value}_{number}>"
        self._entries[token] = (kind, value, spellings)
        return token

    def originals(self) -> dict[str, tuple[Kind, str]]:
        return {token: (kind, value) for token, (kind, value, _) in self._entries.items()}
