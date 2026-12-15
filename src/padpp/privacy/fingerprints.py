"""Scrambled, one-way versions of values, made with a secret key.

A fingerprint lets us find "the same file" or "the same ID" again without keeping it. It is an
HMAC (a hash that needs the key), so someone who steals the database cannot guess an ID by
hashing guesses. Without the key the fingerprints mean nothing. Task 19 adds the ID kinds.
"""

import hashlib
import hmac


def file_fingerprint(key: bytes, data: bytes) -> str:
    return hmac.new(key, b"file:" + data, hashlib.sha256).hexdigest()
