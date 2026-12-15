"""Sealing data with AES-256-GCM, and the per-document keys that are kept sealed by a master key.

Nothing here writes a value, a key or an exception message anywhere. Errors carry no data.
"""

import os
import sqlite3
from contextlib import closing

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from padpp.storage.db import Database

KEY_BYTES = 32
NONCE_BYTES = 12
TAG_BYTES = 16


class KeyGone(Exception):
    """The document has no key: it was never made, or it was destroyed on purpose."""


class KeyExists(Exception):
    """A document's key is never replaced, because that would orphan what it sealed."""


def _check_key(key: bytes) -> None:
    # The message says only what is wrong with the size, never the key.
    if not isinstance(key, bytes) or len(key) != KEY_BYTES:
        raise ValueError(f"a key must be {KEY_BYTES} bytes")


def seal(key: bytes, data: bytes, context: str) -> bytes:
    """Lock `data`. The result is a fresh random nonce followed by the ciphertext and tag.

    `context` is not stored; it is mixed into the tag, so the blob only opens for the same
    context. Used to tie a blob to its document, so a copy moved elsewhere is refused.
    """
    _check_key(key)
    # 96 random bits per message. Random nonces are safe while one key seals far fewer
    # than 2**32 messages, which a per-document key does.
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, data, context.encode("utf-8"))


def unseal(key: bytes, blob: bytes, context: str) -> bytes:
    """Open a blob from `seal`. Wrong key, wrong context or changed bytes raise InvalidTag."""
    _check_key(key)
    if len(blob) < NONCE_BYTES + TAG_BYTES:
        raise InvalidTag
    return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], context.encode("utf-8"))


class KeyRing:
    """One random key per document, stored only after the master key has sealed it."""

    def __init__(self, db: Database, master_key: bytes):
        _check_key(master_key)
        self._db = db
        self._master = master_key

    @staticmethod
    def _context(document_id: str) -> str:
        # Ties the sealed key to its row, so swapping two rows is noticed.
        return f"key:{document_id}"

    def create(self, document_id: str) -> bytes:
        key = os.urandom(KEY_BYTES)
        wrapped = seal(self._master, key, self._context(document_id))
        with closing(self._db.connect()) as conn:
            try:
                with conn:
                    conn.execute(
                        "INSERT INTO document_keys (document_id, wrapped_key) VALUES (?, ?)",
                        (document_id, wrapped),
                    )
            except sqlite3.IntegrityError:
                raise KeyExists from None
        return key

    def get(self, document_id: str) -> bytes:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT wrapped_key FROM document_keys WHERE document_id = ?", (document_id,)
            ).fetchone()
        if row is None:
            raise KeyGone
        return unseal(self._master, row[0], self._context(document_id))

    def destroy(self, document_id: str) -> None:
        """Delete the key. What it sealed can no longer be read by anyone."""
        with closing(self._db.connect()) as conn:
            with conn:
                conn.execute("DELETE FROM document_keys WHERE document_id = ?", (document_id,))
            # Copy the change out of the write-ahead log into the file and empty the log, so
            # the old sealed key is not left in either. If another connection is mid-read the
            # checkpoint can stop early; the key row is already deleted, so the data is
            # unreadable either way and this is the second line of defence.
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
