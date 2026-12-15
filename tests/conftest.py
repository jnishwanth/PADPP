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


# ---- The whole service, for unit tests of the pieces that make it up ----


class FakeClock:
    """The service's time. It moves only when a test moves it."""

    def __init__(self):
        from datetime import UTC, datetime

        self.now = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def add(self, **duration):
        from datetime import timedelta

        self.now += timedelta(**duration)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def env(tmp_path):
    """Settings for a service in a temp folder, with a copy of config/ and random keys."""
    import base64
    import shutil

    shutil.copytree(CONFIG, tmp_path / "config")

    def key():
        return base64.b64encode(secrets.token_bytes(32)).decode()

    return {
        "PADPP_DATA_FOLDER": str(tmp_path / "data"),
        "PADPP_CONFIG_FOLDER": str(tmp_path / "config"),
        "PADPP_MASTER_KEY": key(),
        "PADPP_FINGERPRINT_KEY": key(),
        "PADPP_VIEWER_KEY": "viewer-" + secrets.token_urlsafe(16),
        "PADPP_PRIVILEGED_KEY": "privileged-" + secrets.token_urlsafe(16),
        "PADPP_ADMIN_KEY": "admin-" + secrets.token_urlsafe(16),
    }


@pytest.fixture
def fake_finder():
    """A finder with the two layers that need no model (ID shapes, context words), so a test
    of the service does not load 7 GB of detectors."""
    from padpp.privacy.detectors.context import ContextDetector
    from padpp.privacy.detectors.id_shapes import IdShapes
    from padpp.privacy.finder import PiiFinder

    detectors = [IdShapes(), ContextDetector()]
    return PiiFinder(detectors, required=[d.name for d in detectors])


@pytest.fixture
def services(env, clock, fake_finder):
    from padpp.services import build_services
    from padpp.settings import Settings

    waits = []
    built = build_services(
        Settings.from_env(env), clock=clock, sleep=waits.append, finder=fake_finder
    )
    built.waits = waits
    return built


@pytest.fixture
def tools():
    from padpp.readers.document import load_tools

    return load_tools(CONFIG / "tools.yaml")


@pytest.fixture
def read(tools):
    """A generated sample, read into a RawDocument."""
    from padpp.readers.document import read_document

    return lambda sample: read_document(sample.data, tools)


@pytest.fixture
def read_text():
    """A line or two of text as a one-page RawDocument."""
    from padpp.models import Page, RawDocument, Word

    def make(text: str) -> RawDocument:
        words, at = [], 0
        for word in text.split():
            at = text.index(word, at)
            words.append(Word(word, at, at + len(word), (0, 0, 0, 0), 1.0))
            at += len(word)
        return RawDocument([Page(1, text, words, False)])

    return make
