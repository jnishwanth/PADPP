"""Loads our pytest plugin, which adds @req, @pending and --requirements.

Also the storage fixtures that tests/privacy and tests/storage share: a database in a temp
folder, a key ring on it, and the real redaction rules from config/.
"""

import secrets
from pathlib import Path

import pytest

pytest_plugins = ["tests.plugin"]

CONFIG = Path(__file__).resolve().parents[1] / "config"


def raw_bytes(db_path: Path) -> bytes:
    """Everything a thief of the data folder would get: the database and its side files."""
    return b"".join(
        p.read_bytes()
        for p in (db_path, *(db_path.with_name(db_path.name + s) for s in ("-wal", "-shm")))
        if p.exists()
    )


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "padpp.db"


@pytest.fixture
def db(db_path):
    from padpp.storage.db import Database

    return Database(db_path)


@pytest.fixture
def master_key():
    return secrets.token_bytes(32)


@pytest.fixture
def keys(db, master_key):
    from padpp.privacy.crypto import KeyRing

    return KeyRing(db, master_key)


@pytest.fixture
def rules():
    from padpp.privacy.redaction import RedactionRules

    return RedactionRules.load(CONFIG / "redaction.yaml")


@pytest.fixture
def vault(db, keys, rules):
    """A vault with two documents, d1 and d2, that already have their keys."""
    from padpp.privacy.vault import Vault

    keys.create("d1")
    keys.create("d2")
    return Vault(db, keys, rules)
