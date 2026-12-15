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

# The IDs that point at one person or household, so that two documents with the same one are
# linked. Names and addresses are not here: two people share them.
LINKABLE = frozenset({Kind.PAN, Kind.AADHAAR, Kind.PHONE, Kind.CONSUMER_NO})


def file_fingerprint(key: bytes, data: bytes) -> str:
    return hmac.new(key, b"file:" + data, hashlib.sha256).hexdigest()


def _plain(value: str) -> str:
    """Letters and digits only, in capitals: "abcde 1234f" and "ABCDE-1234-F" are one PAN."""
    kept = (c for c in unicodedata.normalize("NFKC", value) if c.isalnum())
    return "".join(kept).upper()


def fingerprint(key: bytes, kind: Kind, value: str) -> str:
    # "id:" and the kind keep an ID apart from a file and from an ID of another kind.
    message = f"id:{Kind(kind).value}:{_plain(value)}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def id_fingerprints(key: bytes, originals: dict[str, tuple[Kind, str]]) -> set[tuple[Kind, str]]:
    """(kind, fingerprint) for each linkable ID among a document's hidden values."""
    return {
        (kind, fingerprint(key, kind, value))
        for kind, value in originals.values()
        if kind in LINKABLE and _plain(value)
    }
