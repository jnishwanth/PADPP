"""Builds every part of the service once, from the settings, so the API, the worker and the
tests all use the same pieces."""

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from padpp.doctypes import handlers_for
from padpp.privacy.crypto import KeyRing
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.vault import Vault
from padpp.readers.document import Tools, load_tools
from padpp.settings import Settings
from padpp.storage.db import Database
from padpp.storage.documents import Documents
from padpp.storage.files import EncryptedFiles

if TYPE_CHECKING:
    from padpp.privacy.finder import PiiFinder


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
    # Makes the finder when first asked: the models take seconds and gigabytes to load, and the
    # web process never reads a document.
    get_finder: Callable[[], "PiiFinder"]
    # The LLM connectors, by zone. Task 12 fills them in.
    providers: dict = field(default_factory=dict)

    @property
    def finder(self) -> "PiiFinder":
        return self.get_finder()


def build_services(
    settings: Settings,
    providers: dict | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    finder: "PiiFinder | None" = None,
) -> Services:
    """`providers`, `clock` and `sleep` exist so that a test can watch the LLMs and move time,
    and `finder` so that a test need not load the detector models."""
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
        handlers=handlers_for(settings.config_folder),
        documents=Documents(db, clock),
        get_finder=(lambda: finder) if finder else _finder_when_asked(settings),
        providers=dict(providers or {}),
    )


# Finders whose models all loaded, by folder. A second service in one process (a test, a
# restart) reuses the first one's models instead of holding another 7 GB.
_LOADED: dict[Path, "PiiFinder"] = {}


def _finder_when_asked(settings: Settings) -> Callable[[], "PiiFinder"]:
    made: list = []

    def get() -> "PiiFinder":
        if not made:
            # torch prints a note of its own the first time it is imported, in a format that is
            # not JSON, and our log lines are JSON and nothing else. Its own level setting does
            # not hold during the import, so nothing is logged while it loads.
            for name in ("TQDM_DISABLE", "HF_HUB_DISABLE_PROGRESS_BARS"):
                os.environ.setdefault(name, "1")  # loading the weights draws a bar on stderr
            before = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            try:
                from padpp.privacy.finder import build_finder  # imports torch: only when needed
            finally:
                logging.disable(before)

            folder = Path(settings.models_folder).resolve()
            if folder not in _LOADED:
                built = build_finder(settings.models_folder, settings.config_folder)
                if not built.ready:
                    # Not kept: this service goes on without models, and a later one may find them.
                    made.append(built)
                    return built
                _LOADED[folder] = built
            made.append(_LOADED[folder])
        return made[0]

    return get
