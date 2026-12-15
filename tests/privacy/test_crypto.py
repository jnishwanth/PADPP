import secrets
import sqlite3
import time
from contextlib import closing

import pytest
from cryptography.exceptions import InvalidTag

from padpp.privacy.crypto import KeyExists, KeyGone, KeyRing, seal, unseal
from tests.conftest import raw_bytes

KEY = secrets.token_bytes(32)


def wrapped_key(db, document_id):
    with closing(db.connect()) as conn:
        [(blob,)] = conn.execute(
            "SELECT wrapped_key FROM document_keys WHERE document_id = ?", (document_id,)
        ).fetchall()
    return blob


def test_sealed_data_comes_back_and_hides_the_text():
    blob = seal(KEY, b"hello world, K. Murugan", "doc1")
    assert b"Murugan" not in blob
    assert unseal(KEY, blob, "doc1") == b"hello world, K. Murugan"


def test_sealing_twice_gives_two_different_blobs():
    # A fresh random nonce each time: a repeated nonce under one key would break AES-GCM.
    blobs = {seal(KEY, b"same", "doc1") for _ in range(50)}
    assert len(blobs) == 50
    assert len({blob[:12] for blob in blobs}) == 50  # the nonces


def test_changed_or_moved_data_is_refused():
    blob = seal(KEY, b"hello", "doc1")
    with pytest.raises(InvalidTag):
        unseal(KEY, blob, "doc2")
    with pytest.raises(InvalidTag):
        unseal(KEY, blob[:-1] + b"x", "doc1")


def test_a_changed_nonce_or_a_short_blob_or_another_key_is_refused():
    blob = seal(KEY, b"hello", "doc1")
    with pytest.raises(InvalidTag):
        unseal(KEY, bytes([blob[0] ^ 1]) + blob[1:], "doc1")
    with pytest.raises(InvalidTag):
        unseal(KEY, blob[:20], "doc1")
    with pytest.raises(InvalidTag):
        unseal(KEY, b"", "doc1")
    with pytest.raises(InvalidTag):
        unseal(secrets.token_bytes(32), blob, "doc1")


def test_the_error_for_wrong_data_carries_no_data():
    blob = seal(KEY, b"secret text K. Murugan", "doc-of-murugan")
    with pytest.raises(InvalidTag) as caught:
        unseal(KEY, blob, "another")
    assert str(caught.value) == "" and caught.value.args == ()


def test_a_key_that_is_not_32_bytes_is_refused_without_echoing_it():
    short = b"short-key-material"
    with pytest.raises(ValueError) as caught:
        seal(short, b"x", "doc1")
    assert short.decode() not in str(caught.value)
    with pytest.raises(ValueError):
        unseal(short, b"x" * 40, "doc1")


def test_each_document_gets_its_own_key_and_it_comes_back(keys):
    a, b = keys.create("d1"), keys.create("d2")
    assert len(a) == len(b) == 32 and a != b
    assert keys.get("d1") == a and keys.get("d2") == b


def test_a_key_is_only_stored_sealed_by_the_master_key(keys, db, db_path, master_key):
    k = keys.create("d1")
    assert k not in raw_bytes(db_path) and master_key not in raw_bytes(db_path)
    assert unseal(master_key, wrapped_key(db, "d1"), "key:d1") == k


def test_a_new_key_ring_with_the_same_master_key_reads_the_keys(db, keys, master_key):
    k = keys.create("d1")
    assert KeyRing(db, master_key).get("d1") == k


def test_another_master_key_cannot_open_the_document_keys(db, keys):
    keys.create("d1")
    with pytest.raises(InvalidTag):
        KeyRing(db, secrets.token_bytes(32)).get("d1")


def test_a_wrapped_key_moved_to_another_document_is_refused(db, keys):
    keys.create("d1")
    keys.create("d2")
    with closing(db.connect()) as conn, conn:
        conn.execute(
            "UPDATE document_keys SET wrapped_key = (SELECT wrapped_key FROM document_keys "
            "WHERE document_id = 'd1') WHERE document_id = 'd2'"
        )
    with pytest.raises(InvalidTag):
        keys.get("d2")


def test_a_key_is_never_replaced(keys):
    k = keys.create("d1")
    with pytest.raises(KeyExists):
        keys.create("d1")
    assert keys.get("d1") == k


def test_an_unknown_document_has_no_key(keys):
    with pytest.raises(KeyGone):
        keys.get("never-made")


def test_the_master_key_must_be_32_bytes(db):
    with pytest.raises(ValueError):
        KeyRing(db, b"too short")


def test_destroyed_key_cannot_be_recovered(keys, db_path):
    k = keys.create("d1")
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        keys.get("d1")
    assert k not in raw_bytes(db_path)  # includes the write-ahead file


def test_the_sealed_key_is_wiped_from_every_database_file_when_destroyed(keys, db, db_path):
    keys.create("d1")
    keys.create("d2")
    blob = wrapped_key(db, "d1")
    assert blob in raw_bytes(db_path)  # the check below could pass for the wrong reason
    keys.destroy("d1")
    assert blob not in raw_bytes(db_path)
    assert keys.get("d2")  # the other document is untouched


def test_destroying_ends_with_an_emptied_write_ahead_file(keys, db_path):
    keys.create("d1")
    keys.destroy("d1")
    wal = db_path.with_name(db_path.name + "-wal")
    assert not wal.exists() or wal.stat().st_size == 0


def test_destroying_a_key_twice_is_fine(keys):
    keys.create("d1")
    keys.destroy("d1")
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        keys.get("d1")


def test_a_key_that_is_gone_stays_gone_after_the_master_key_is_used_again(db, keys, master_key):
    keys.create("d1")
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        KeyRing(db, master_key).get("d1")


def test_the_wipe_does_not_wait_for_every_connection_to_close(keys, db, db_path):
    # With another connection still open, SQLite does not empty the write-ahead file by
    # itself on close, so the checkpoint at the end of `destroy` is what removes the old key.
    keys.create("d1")
    blob = wrapped_key(db, "d1")
    with closing(db.connect()) as other:
        other.execute("SELECT count(*) FROM document_keys").fetchall()
        keys.destroy("d1")
        assert blob not in raw_bytes(db_path)


def test_a_reader_that_will_not_finish_does_not_stall_destroy_and_the_wipe_is_finished_later(
    keys, db, db_path
):
    keys.create("d1")
    keys.create("d2")
    blob = wrapped_key(db, "d1")
    reader = db.connect()
    reader.isolation_level = None
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM document_keys").fetchall()  # holds an old snapshot
    started = time.monotonic()
    keys.destroy("d1")
    assert time.monotonic() - started < 2
    with pytest.raises(KeyGone):  # the key is gone at once, whatever the files hold
        keys.get("d1")
    assert keys.pending_wipes() == 1
    assert blob in raw_bytes(db_path)  # the checkpoint could not finish while the reader lives
    reader.execute("COMMIT")
    reader.close()
    assert keys.finish_wipes() == 0
    assert blob not in raw_bytes(db_path)
    assert keys.pending_wipes() == 0
    assert keys.get("d2")


def test_a_wipe_that_finished_leaves_nothing_pending(keys):
    keys.create("d1")
    keys.destroy("d1")
    assert keys.pending_wipes() == 0
    assert keys.finish_wipes() == 0


class _LockedWhenClearing:
    """A connection that behaves as if a writer started just after the checkpoint finished:
    clearing the pending row is refused as 'database is locked'."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def __enter__(self):
        self._real.__enter__()
        return self

    def __exit__(self, *exc):
        return self._real.__exit__(*exc)

    def execute(self, sql, *args):
        if sql.startswith("DELETE FROM pending_wipes"):
            raise sqlite3.OperationalError("database is locked")
        return self._real.execute(sql, *args)


def test_a_writer_that_starts_after_the_checkpoint_does_not_make_destroy_fail(
    keys, db, db_path, monkeypatch
):
    keys.create("d1")
    blob = wrapped_key(db, "d1")
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: _LockedWhenClearing(real_connect()))
    keys.destroy("d1")  # must not raise, though it could not clear its own note
    with pytest.raises(KeyGone):
        keys.get("d1")
    assert keys.pending_wipes() == 1  # left for the next try
    monkeypatch.undo()
    assert keys.finish_wipes() == 0
    assert blob not in raw_bytes(db_path)
