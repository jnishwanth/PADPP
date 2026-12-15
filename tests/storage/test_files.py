import os
import stat

import pytest

from padpp.privacy.crypto import KeyGone
from padpp.storage.files import EncryptedFiles, OriginalGone

PDF = b"%PDF-1.7 pretend bill of K. Murugan, consumer 1234567890"


@pytest.fixture
def files(tmp_path, keys):
    return EncryptedFiles(tmp_path / "originals", keys)


def test_a_file_comes_back_with_its_name(files, keys):
    keys.create("d1")
    files.save("d1", PDF, "Murugan bill.pdf")
    assert files.load("d1") == (PDF, "Murugan bill.pdf")


def test_nothing_readable_is_in_the_folder(files, keys, tmp_path):
    keys.create("d1")
    files.save("d1", PDF, "Murugan bill.pdf")
    on_disk = [p for p in (tmp_path / "originals").rglob("*") if p.is_file()]
    assert on_disk
    for path in on_disk:
        for secret in (b"Murugan", b"1234567890", b"%PDF", b".pdf"):
            assert secret not in path.read_bytes() and secret.decode() not in path.name


def test_no_file_is_saved_without_a_key(files, tmp_path):
    with pytest.raises(KeyGone):
        files.save("d1", PDF, "a.pdf")
    assert not [p for p in (tmp_path / "originals").rglob("*") if p.is_file()]


def test_one_documents_key_cannot_open_another_documents_file(files, keys, tmp_path):
    keys.create("d1")
    keys.create("d2")
    files.save("d1", PDF, "a.pdf")
    folder = tmp_path / "originals"
    (folder / "d1.bin").rename(folder / "d2.bin")
    from cryptography.exceptions import InvalidTag

    with pytest.raises(InvalidTag):
        files.load("d2")


def test_a_deleted_file_is_gone_and_the_key_stays(files, keys):
    keys.create("d1")
    files.save("d1", PDF, "a.pdf")
    files.delete("d1")
    with pytest.raises(OriginalGone):
        files.load("d1")
    assert keys.get("d1")  # the vault still needs it
    files.delete("d1")  # deleting twice is fine


def test_without_the_key_the_file_cannot_be_read(files, keys):
    keys.create("d1")
    files.save("d1", PDF, "a.pdf")
    keys.destroy("d1")
    with pytest.raises(KeyGone):
        files.load("d1")


def test_saving_again_replaces_the_file(files, keys):
    keys.create("d1")
    files.save("d1", PDF, "a.pdf")
    files.save("d1", b"new", "b.pdf")
    assert files.load("d1") == (b"new", "b.pdf")


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "a b", "d1.bin", "x" * 200, ".."])
def test_a_document_id_cannot_point_outside_the_folder(files, bad):
    for call in (
        lambda: files.save(bad, b"x", "a.pdf"),
        lambda: files.load(bad),
        lambda: files.delete(bad),
    ):
        with pytest.raises(ValueError) as caught:
            call()
        assert bad not in str(caught.value) or bad == ""


def test_no_temporary_file_is_left_behind(files, keys, tmp_path):
    keys.create("d1")
    files.save("d1", PDF, "a.pdf")
    assert [p.name for p in (tmp_path / "originals").iterdir()] == ["d1.bin"]


def test_a_file_name_that_is_not_valid_text_is_refused_without_quoting_it(files, keys):
    keys.create("d1")
    with pytest.raises(ValueError) as caught:
        files.save("d1", PDF, "Murugan_\udcff_bill.pdf")
    error = caught.value
    # UnicodeEncodeError holds the text in `.object`, so it must not be what is raised.
    assert type(error) is ValueError and "Murugan" not in str(error)
    assert error.__context__ is None and error.__cause__ is None


def test_a_failed_save_leaves_no_temporary_file(files, keys, tmp_path, monkeypatch):
    keys.create("d1")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        files.save("d1", PDF, "a.pdf")
    monkeypatch.undo()
    assert not [p for p in (tmp_path / "originals").iterdir()]


def test_the_folder_is_private_to_the_owner_and_so_are_the_files(files, keys, tmp_path):
    keys.create("d1")
    files.save("d1", PDF, "a.pdf")
    folder = tmp_path / "originals"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / "d1.bin").stat().st_mode) == 0o600


def test_the_database_file_is_private_to_the_owner(db, db_path):
    assert stat.S_IMODE(db_path.stat().st_mode) == 0o600


def test_a_data_folder_made_for_the_database_is_private(tmp_path):
    from padpp.storage.db import Database

    Database(tmp_path / "new" / "padpp.db")
    assert stat.S_IMODE((tmp_path / "new").stat().st_mode) == 0o700
