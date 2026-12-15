"""Builds every part of the service once, from the settings, so the API, the worker and the
tests all use the same pieces."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from padpp.doctypes import HANDLERS
from padpp.doctypes.eb_bill import EbBill
from padpp.models import DocType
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
        tools=load_tools(settings.config_folder / "tools.yaml"),
        handlers=build_handlers(settings.config_folder),
        documents=Documents(db, clock),
        providers=dict(providers or {}),
    )


def build_handlers(config: Path) -> dict:
    """The document types. The bill rules read their boards and labels from this config folder,
    not from the copy that came with the code, so editing config/ changes what they read."""
    return {**HANDLERS, DocType.EB_BILL: EbBill.from_config(config)}
