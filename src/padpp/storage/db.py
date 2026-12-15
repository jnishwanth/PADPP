"""The one SQLite file. Every connection wipes what it deletes and logs ahead of writing."""

import os
import sqlite3
from pathlib import Path

# Dates are ISO text. Ids are text so that a later task can choose how to make them.
# The vault holds sealed values only (see privacy/vault.py); nothing here is readable.
# Later tasks may add columns; they must not add a place to keep a plain personal value.
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    doc_type TEXT,
    sensitivity TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    state TEXT NOT NULL,           -- queued, running, completed or failed
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    run_after TEXT,                -- a job that crashed waits until this time
    error TEXT                     -- a code such as damaged_file, never a message
);
CREATE TABLE IF NOT EXISTS results (
    document_id TEXT PRIMARY KEY,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_keys (
    document_id TEXT PRIMARY KEY,
    wrapped_key BLOB NOT NULL
);
-- A destroyed key whose old sealed bytes may still be in the database file. Holds no data:
-- only a count of wipes to finish (KeyRing.finish_wipes), so a busy reader cannot stop one.
CREATE TABLE IF NOT EXISTS pending_wipes (
    wipe_id INTEGER PRIMARY KEY AUTOINCREMENT,
    queued_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS vault (
    document_id TEXT NOT NULL,
    token TEXT NOT NULL,
    kind TEXT NOT NULL,
    sealed_value BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (document_id, token)
);
CREATE TABLE IF NOT EXISTS fingerprints (
    document_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    fingerprint TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS fingerprints_lookup ON fingerprints (kind, fingerprint);
-- Running totals for /metrics. Names are fixed words, and a count is a number: nothing personal.
CREATE TABLE IF NOT EXISTS counters (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL DEFAULT 0
);
-- One row per LLM call, sent or blocked (gateway/audit.py). Exactly the fields the brief asks
-- for: never the prompt, the reply or a value. prompt_hash is NULL when nothing was sent.
CREATE TABLE IF NOT EXISTS llm_calls (
    document_id TEXT NOT NULL,
    model TEXT,
    zone TEXT,
    policy TEXT NOT NULL,
    prompt_hash TEXT,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    ms INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS access_log (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    role TEXT,
    action TEXT NOT NULL,
    document_id TEXT
);
"""


class Database:
    """Makes the file and its tables, then hands out connections.

    The caller closes each one (`with closing(db.connect()) as conn, conn:` also commits).
    A connection per use keeps the API and the worker, which run in different threads, apart.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        conn = self.connect()
        try:
            with conn:
                conn.executescript(SCHEMA)
        finally:
            conn.close()
        # The write-ahead and shared-memory files SQLite makes copy this file's permissions.
        os.chmod(self.path, 0o600)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        # secure_delete: freed pages are overwritten with zeros, so a deleted key is not left
        # in the file. It is per connection, so every connection sets it. WAL keeps readers
        # and the writer from blocking each other; the log is emptied by a checkpoint.
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn
