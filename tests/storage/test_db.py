import sqlite3
from contextlib import closing

from padpp.storage.db import Database

TABLES = {
    "documents",
    "jobs",
    "results",
    "document_keys",
    "vault",
    "fingerprints",
    "llm_calls",
    "access_log",
}


def test_every_table_the_plan_names_exists(db):
    with closing(db.connect()) as conn:
        found = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert TABLES <= found


def test_the_vault_table_has_a_document_id_column(db):
    with closing(db.connect()) as conn:
        assert "document_id" in [r[1] for r in conn.execute("PRAGMA table_info(vault)")]


def test_deleted_data_is_wiped_and_the_log_is_write_ahead(db):
    with closing(db.connect()) as conn:
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_a_deleted_row_leaves_no_bytes_behind(db, db_path):
    from tests.conftest import raw_bytes

    marker = b"ZZ-marker-that-must-vanish-ZZ"
    with closing(db.connect()) as conn, conn:
        conn.execute("INSERT INTO document_keys VALUES ('d1', ?)", (marker,))
    with closing(db.connect()) as conn, conn:
        conn.execute("DELETE FROM document_keys")
    with closing(db.connect()) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert marker not in raw_bytes(db_path)


def test_opening_the_same_file_again_keeps_the_data(db, db_path):
    with closing(db.connect()) as conn, conn:
        conn.execute("INSERT INTO document_keys VALUES ('d1', x'00')")
    with closing(Database(db_path).connect()) as conn:
        assert conn.execute("SELECT document_id FROM document_keys").fetchall() == [("d1",)]


def test_the_data_folder_is_made_if_missing(tmp_path):
    path = tmp_path / "a" / "b" / "padpp.db"
    Database(path)
    assert path.exists() and sqlite3.connect(path).close() is None


def test_the_data_folder_holds_exactly_one_sqlite_file(db, db_path):
    with closing(db.connect()) as conn, conn:
        conn.execute("INSERT INTO document_keys VALUES ('d1', x'00')")
    assert [
        p.name for p in db_path.parent.iterdir() if p.read_bytes()[:15] == b"SQLite format 3"
    ] == ["padpp.db"]
