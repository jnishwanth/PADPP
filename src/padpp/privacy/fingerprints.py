"""Scrambled, one-way versions of values, made with a secret key.

A fingerprint lets us find "the same file" or "the same ID" again without keeping it. It is an
HMAC (a hash that needs the key), so someone who steals the database cannot guess an ID by
hashing guesses. Without the key the fingerprints mean nothing.

IDs are fingerprinted so that one request can erase every document that names the same person.
"""

import hashlib
import hmac
import unicodedata

from padpp.models import Kind
from padpp.values.numbers import to_ascii_digits

# The IDs that point at one person or household, so that two documents with the same one are
# linked. Names and addresses are not here: two people share them.
PHONE_DIGITS = 10  # an Indian mobile number, without +91 or a leading 0
LINKABLE = frozenset({Kind.PAN, Kind.AADHAAR, Kind.PHONE, Kind.CONSUMER_NO})


def file_fingerprint(key: bytes, data: bytes) -> str:
    return hmac.new(key, b"file:" + data, hashlib.sha256).hexdigest()


def _plain(kind: Kind, value: str) -> str:
    """Letters and digits only, in capitals, with digits of any script as 0-9: "abcde 1234f" and
    "ABCDE-1234-F" are one PAN. A phone keeps its last ten digits, because a document may print
    it as "+91 98765 43210", "098765 43210" or "98765 43210" and it is one number."""
    kept = (c for c in to_ascii_digits(unicodedata.normalize("NFKC", value)) if c.isalnum())
    plain = "".join(kept).upper()
    return plain[-PHONE_DIGITS:] if kind == Kind.PHONE else plain


def fingerprint(key: bytes, kind: Kind, value: str) -> str:
    # "id:" and the kind keep an ID apart from a file and from an ID of another kind.
    kind = Kind(kind)
    message = f"id:{kind.value}:{_plain(kind, value)}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def id_fingerprints(key: bytes, originals: dict[str, tuple[Kind, str]]) -> set[tuple[Kind, str]]:
    """(kind, fingerprint) for each linkable ID among a document's hidden values."""
    return {
        (kind, fingerprint(key, kind, value))
        for kind, value in originals.values()
        if kind in LINKABLE and _plain(kind, value)
    }
