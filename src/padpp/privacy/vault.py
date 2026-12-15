"""Keeps the real value behind each token, sealed with the document's own key."""

from contextlib import closing

from padpp.models import Kind, Sensitivity
from padpp.privacy.crypto import KeyRing, seal, unseal
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.tokens import TokenBook
from padpp.storage.db import Database


class Vault:
    def __init__(self, db: Database, keys: KeyRing, rules: RedactionRules):
        self._db = db
        self._keys = keys
        self._rules = rules

    @staticmethod
    def _context(document_id: str, token: str) -> str:
        # Tied to the document and the token, so an entry moved to another row is refused.
        return f"vault:{document_id}:{token}"

    def save(self, book: TokenBook, sensitivity: Sensitivity) -> None:
        document_id = book.document_id
        key = self._keys.get(document_id)  # raises KeyGone before anything is written
        rows = []
        for token, (kind, value) in book.originals().items():
            # The first check is the file's, the second is ours and cannot be edited away:
            # a full Aadhaar number never reaches the database, whatever the file says.
            keep_full = self._rules.rule(kind, sensitivity).vault == "full"
            if kind == Kind.AADHAAR or not keep_full:
                value = self._rules.mask(kind, value)
            sealed = seal(key, value.encode("utf-8"), self._context(document_id, token))
            rows.append((document_id, token, kind.value, sealed))
        # One transaction: the document's old entries go and the new ones arrive together, so
        # a rerun that finds fewer values cannot leave the earlier run's values behind.
        with closing(self._db.connect()) as conn, conn:
            conn.execute("DELETE FROM vault WHERE document_id = ?", (document_id,))
            conn.executemany(
                "INSERT INTO vault (document_id, token, kind, sealed_value) "
                "VALUES (?, ?, ?, ?)",
                rows,
            )

    def load(self, document_id: str) -> dict[str, str]:
        key = self._keys.get(document_id)
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT token, sealed_value FROM vault WHERE document_id = ?", (document_id,)
            ).fetchall()
        return {
            token: unseal(key, sealed, self._context(document_id, token)).decode("utf-8")
            for token, sealed in rows
        }
