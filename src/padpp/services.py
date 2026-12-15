"""Builds every part of the service once, from the settings, so the API, the worker and the
tests all use the same pieces."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from padpp.doctypes import handlers_for
from padpp.privacy.crypto import KeyRing
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.vault import Vault
from padpp.readers.document import Tools, load_tools
from padpp.settings import Settings
from padpp.storage.db import Database
from padpp.storage.documents import Documents
from padpp.storage.files import EncryptedFiles


@dataclass
class Services:
    settings: Settings
    clock: Callable[[], datetime]
    sleep: Callable[[float], None]
    db: Database
    keys: KeyRing
    files: EncryptedFiles
    vault: Vault
    rules: RedactionRules
    tools: Tools
    handlers: dict
    documents: Documents
    # The LLM connectors, by zone. Task 12 fills them in.
    providers: dict = field(default_factory=dict)


def build_services(
    settings: Settings,
    providers: dict | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Services:
    """`providers`, `clock` and `sleep` exist so that a test can watch the LLMs and move time."""
    clock = clock or (lambda: datetime.now(UTC))
    db = Database(settings.data_folder / "padpp.db")
    keys = KeyRing(db, settings.master_key)
    rules = RedactionRules.load(settings.config_folder / "redaction.yaml")
    return Services(
        settings=settings,
        clock=clock,
        sleep=sleep or time.sleep,
        db=db,
        keys=keys,
        files=EncryptedFiles(settings.data_folder / "files", keys),
        vault=Vault(db, keys, rules),
        rules=rules,
        tools=load_tools(
            settings.config_folder / "tools.yaml", models_folder=settings.models_folder
        ),
        handlers=handlers_for(settings.config_folder),
        documents=Documents(db, clock),
        providers=dict(providers or {}),
    )
