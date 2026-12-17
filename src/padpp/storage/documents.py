"""Documents, their jobs and their results, and the log of who saw real values.

Every time here is the service's clock, so a test can move it. Nothing here holds a personal
value: a result holds tokens and masks, and an error is a code.
"""

import json
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from padpp.storage.db import Database

FILE = "FILE"  # the kind of fingerprint that stands for a whole upload


@dataclass(frozen=True)
class Claim:
    document_id: str
    attempt: int
    exhausted: bool  # it had already used all its tries when it was found


def _stamp(moment: datetime) -> str:
    """Fixed width, so that times sort as text."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Documents:
    def __init__(self, db: Database, clock: Callable[[], datetime]):
        self._db = db
        self._clock = clock

    def _now(self) -> str:
        return _stamp(self._clock())

    # ---- Upload ----

    def find_by_fingerprint(self, fingerprint: str) -> str | None:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT document_id FROM fingerprints WHERE kind = ? AND fingerprint = ?",
                (FILE, fingerprint),
            ).fetchone()
        return row[0] if row else None

    def create(self, document_id: str, fingerprint: str) -> None:
        """The document, its queued job and the fingerprint of its file, all or nothing."""
        now = self._now()
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO documents (document_id, created_at) VALUES (?, ?)", (document_id, now)
            )
            conn.execute(
                "INSERT INTO jobs (job_id, document_id, state, created_at, updated_at)"
                " VALUES (?, ?, 'queued', ?, ?)",
                (document_id, document_id, now, now),
            )
            conn.execute(
                "INSERT INTO fingerprints (document_id, kind, fingerprint) VALUES (?, ?, ?)",
                (document_id, FILE, fingerprint),
            )

    def set_id_fingerprints(self, document_id: str, rows: Iterable[tuple[str, str]]) -> None:
        """(kind, fingerprint) of each ID in the document, replacing what an earlier run found.
        The fingerprint of the file itself stays."""
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "DELETE FROM fingerprints WHERE document_id = ? AND kind != ?", (document_id, FILE)
            )
            # Only while the document is there: an erasure may have landed while the worker ran.
            conn.executemany(
                "INSERT INTO fingerprints (document_id, kind, fingerprint)"
                " SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM documents WHERE document_id = ?)",
                [(document_id, str(kind), fp, document_id) for kind, fp in rows],
            )

    def with_id(self, kind: str, fingerprint: str) -> list[str]:
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT DISTINCT document_id FROM fingerprints WHERE kind = ? AND fingerprint = ?",
                (kind, fingerprint),
            ).fetchall()
        return [row[0] for row in rows]

    # ---- Reading ----

    def status(self, document_id: str) -> str | None:
        """queued, processing, completed or failed. None for a document that is not here."""
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT state FROM jobs WHERE document_id = ?", (document_id,)
            ).fetchone()
        if row is None:
            return None
        return "processing" if row[0] == "running" else row[0]

    def error(self, document_id: str) -> str | None:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT error FROM jobs WHERE document_id = ?", (document_id,)
            ).fetchone()
        return row[0] if row else None

    def load_result(self, document_id: str) -> dict | None:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT body FROM results WHERE document_id = ?", (document_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def type_and_level(self, document_id: str) -> tuple[str | None, str | None]:
        with closing(self._db.connect()) as conn:
            row = conn.execute(
                "SELECT doc_type, sensitivity FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        return (row[0], row[1]) if row else (None, None)

    # ---- The queue ----

    def claim(self, stale_seconds: float = 0.0, max_tries: int = 3) -> Claim | None:
        """Take the oldest job that is ready: queued and not waiting, or running for so long
        that its worker must have died. Counts the try. A job that had already used all its
        tries is failed here and handed back as exhausted."""
        now = self._clock()
        stale = _stamp(now - timedelta(seconds=stale_seconds))
        with closing(self._db.connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")  # no second worker takes the same job
            try:
                row = conn.execute(
                    "SELECT document_id, attempts FROM jobs"
                    " WHERE (state = 'queued' AND (run_after IS NULL OR run_after <= ?))"
                    "    OR (state = 'running' AND updated_at <= ?)"
                    " ORDER BY created_at, rowid LIMIT 1",
                    (_stamp(now), stale),
                ).fetchone()
                if row is None:
                    conn.execute("COMMIT")
                    return None
                document_id, attempts = row
                if attempts >= max_tries:
                    conn.execute(
                        "UPDATE jobs SET state = 'failed', error = 'processing_failed',"
                        " updated_at = ? WHERE document_id = ?",
                        (_stamp(now), document_id),
                    )
                    conn.execute("COMMIT")
                    return Claim(document_id, attempts, True)
                conn.execute(
                    "UPDATE jobs SET state = 'running', attempts = attempts + 1, updated_at = ?"
                    " WHERE document_id = ?",
                    (_stamp(now), document_id),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        return Claim(document_id, attempts + 1, False)

    def finish(self, document_id: str, body: dict, doc_type: str, level: str) -> None:
        """Save the result, replacing any older one, and mark the job completed."""
        now = self._now()
        with closing(self._db.connect()) as conn, conn:
            # Only while the document is there: an erasure may have landed while the worker ran.
            conn.execute(
                "INSERT OR REPLACE INTO results (document_id, body)"
                " SELECT ?, ? WHERE EXISTS (SELECT 1 FROM documents WHERE document_id = ?)",
                (document_id, json.dumps(body), document_id),
            )
            conn.execute(
                "UPDATE documents SET doc_type = ?, sensitivity = ? WHERE document_id = ?",
                (doc_type, level, document_id),
            )
            conn.execute(
                "UPDATE jobs SET state = 'completed', error = NULL, updated_at = ?"
                " WHERE document_id = ?",
                (now, document_id),
            )

    def fail(self, document_id: str, code: str) -> None:
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "UPDATE jobs SET state = 'failed', error = ?, updated_at = ? WHERE document_id = ?",
                (code, self._now(), document_id),
            )

    def retry_later(self, document_id: str, wait_seconds: float) -> None:
        later = _stamp(self._clock() + timedelta(seconds=wait_seconds))
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "UPDATE jobs SET state = 'queued', run_after = ?, updated_at = ?"
                " WHERE document_id = ?",
                (later, self._now(), document_id),
            )

    def requeue_running(self) -> int:
        """When a worker starts: a job still running belonged to a worker that is gone."""
        with closing(self._db.connect()) as conn, conn:
            return conn.execute(
                "UPDATE jobs SET state = 'queued', run_after = NULL WHERE state = 'running'"
            ).rowcount

    # ---- Erasing and expiring ----

    def forget(self, document_id: str) -> None:
        """Every row about the document: its record, job, result and fingerprints. Not its key or
        vault (those have their own owners), and not the audit tables."""
        with closing(self._db.connect()) as conn, conn:
            for table in ("results", "jobs", "fingerprints", "documents"):
                conn.execute(f"DELETE FROM {table} WHERE document_id = ?", (document_id,))

    def forget_file(self, document_id: str) -> None:
        """Drop the fingerprint of the upload, so that the same file is a new document."""
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "DELETE FROM fingerprints WHERE document_id = ? AND kind = ?", (document_id, FILE)
            )

    def made_before(self, moment: datetime) -> list[str]:
        """Documents uploaded at or before this moment that still have their key."""
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT d.document_id FROM documents d"
                " JOIN document_keys k ON k.document_id = d.document_id"
                " WHERE d.created_at <= ? ORDER BY d.created_at",
                (_stamp(moment),),
            ).fetchall()
        return [row[0] for row in rows]

    def finished_before(self, moment: datetime, most: int) -> list[str]:
        """Up to `most` documents, oldest first, uploaded at or before this moment whose job has
        ended (completed or failed), with or without their key: the key goes with the vault,
        earlier than a result may."""
        with closing(self._db.connect()) as conn:
            rows = conn.execute(
                "SELECT d.document_id FROM documents d"
                " JOIN jobs j ON j.document_id = d.document_id"
                " WHERE d.created_at <= ? AND j.state IN ('completed', 'failed')"
                " ORDER BY d.created_at LIMIT ?",
                (_stamp(moment), most),
            ).fetchall()
        return [row[0] for row in rows]

    # ---- Counts for /metrics ----

    def count(self, name: str, by: int = 1) -> None:
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO counters (name, value) VALUES (?, ?)"
                " ON CONFLICT (name) DO UPDATE SET value = value + excluded.value",
                (name, by),
            )

    def counts(self) -> dict[str, int]:
        with closing(self._db.connect()) as conn:
            return dict(conn.execute("SELECT name, value FROM counters").fetchall())

    def llm_calls(self) -> int:
        """Calls that reached an LLM. A blocked call is audited too, with no prompt hash."""
        with closing(self._db.connect()) as conn:
            query = "SELECT count(*) FROM llm_calls WHERE prompt_hash IS NOT NULL"
            return conn.execute(query).fetchone()[0]

    # ---- Who saw real values ----

    def log_access(self, role: str, action: str, document_id: str) -> None:
        with closing(self._db.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO access_log (at, role, action, document_id) VALUES (?, ?, ?, ?)",
                (self._now(), role, action, document_id),
            )

    def access_log(self, document_id: str) -> list[tuple[str, str]]:
        """(action, role) for each entry about this document, oldest first."""
        with closing(self._db.connect()) as conn:
            return conn.execute(
                "SELECT action, role FROM access_log WHERE document_id = ? ORDER BY entry_id",
                (document_id,),
            ).fetchall()
