"""Keeps the real value behind each token, sealed with the document's own key."""

import re
from contextlib import closing

from padpp.models import Kind, Sensitivity
from padpp.privacy.crypto import KeyRing, seal, unseal
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.tokens import TokenBook
from padpp.storage.db import Database

AADHAAR_DIGITS = 12
# Twelve digits, as one run or in groups of four, not part of a longer number. No check digit:
# our fake Aadhaars fail the Verhoeff sum by design, and a misread one would too.
_AADHAAR_RUN = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")
# The one kind that may hold twelve digits as its own value: some boards number consumers so.
_MAY_HOLD_TWELVE = {Kind.CONSUMER_NO}


def _may_be_aadhaar(kind: Kind, value: str) -> bool:
    """An Aadhaar, or a number or code of exactly 12 digits, which a detector may have given
    the wrong label. The vault does not trust the label."""
    if kind == Kind.AADHAAR:
        return True
    return kind in (Kind.NUMBER, Kind.CODE) and sum(c.isdecimal() for c in value) == AADHAAR_DIGITS


def _utf8(value: str) -> bytes:
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError:
        pass
    # Raised outside the `except`, so the error does not carry the original with the value in it.
    raise ValueError("a value is not valid text")


class Vault:
    def __init__(self, db: Database, keys: KeyRing, rules: RedactionRules):
        self._db = db
        self._keys = keys
        self._rules = rules

    @staticmethod
    def _context(document_id: str, token: str, kind: str) -> str:
        # Tied to the document, the token and the kind, so an entry moved to another row, or
        # relabelled in the database, is refused.
        return f"vault:{document_id}:{token}:{kind}"

    def save(self, book: TokenBook, sensitivity: Sensitivity) -> None:
        document_id = book.document_id
        key = self._keys.get(document_id)  # raises KeyGone before anything is written
        rows = []
        for token, (kind, value) in book.originals().items():
            # The first check is the file's, the second is ours and cannot be edited away:
            # a full Aadhaar number never reaches the database, whatever the file says.
            keep_full = self._rules.rule(kind, sensitivity).vault == "full"
            if _may_be_aadhaar(kind, value):
                value = self._rules.mask(Kind.AADHAAR, value)
            else:
                if kind not in _MAY_HOLD_TWELVE:
                    # A finder may have joined an Aadhaar to the words around it ("+91-...-.../
                    # 3841-2753-5946") and given the whole the other kind. The rest of the
                    # value is kept, so it can still be restored.
                    value = _AADHAAR_RUN.sub(lambda m: self._rules.mask(Kind.AADHAAR, m[0]), value)
                if not keep_full:
                    value = self._rules.mask(kind, value)
            sealed = seal(key, _utf8(value), self._context(document_id, token, kind.value))
            rows.append((document_id, token, kind.value, sealed))
        # One transaction: the document's old entries go and the new ones arrive together, so
        # a rerun that finds fewer values cannot leave the earlier run's values behind.
        with closing(self._db.connect()) as conn, conn:
            conn.execute("DELETE FROM vault WHERE document_id = ?", (document_id,))
            conn.executemany(
                "INSERT INTO vault (document_id, token, kind, sealed_value) VALUES (?, ?, ?, ?)",
                rows,
            )

    def load(self, document_id: str) -> dict[str, str]:
        key = self._keys.get(document_id)
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT token, kind, sealed_value FROM vault WHERE document_id = ?", (document_id,)
            ).fetchall()
        return {
            token: unseal(key, sealed, self._context(document_id, token, kind)).decode("utf-8")
            for token, kind, sealed in rows
        }

    def delete(self, document_id: str) -> None:
        """Drop the document's entries. The key is destroyed separately, by whoever ends the
        document, so the database file is wiped once."""
        with closing(self._db.connect()) as conn, conn:
            conn.execute("DELETE FROM vault WHERE document_id = ?", (document_id,))
