"""Ending a document's life: on request (erasure) or on time (expiry).

Originals go first, after a day. The vault and the key go later, after thirty days, and with
the key gone nothing the document sealed can be read by anyone, ourselves included. The result
itself holds only tokens and masks, so it stays, unless PADPP_KEEP_RESULTS_DAYS is set: then the
whole document is erased that many days after upload, once its job has ended, as if erasure
had been asked for.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from padpp.logs import log_event
from padpp.models import Kind
from padpp.privacy.fingerprints import LINKABLE, fingerprint
from padpp.services import Services

RESULTS_PER_SWEEP = 100


@dataclass(frozen=True)
class SweepReport:
    originals_deleted: int
    vaults_expired: int
    wipes_pending: int  # destroyed keys not yet scrubbed from the database file
    results_erased: int = 0


def erase_document(
    services: Services,
    document_id: str,
    role: str = "admin",
    action: str = "erase",
    event: str = "erased",
) -> bool:
    """Remove the document and everything sealed for it. False if there was no such document.
    `role`, `action` and `event` are what the access log and the log record: an admin's
    erasure, or the sweep's.

    The key goes first: from then on nothing sealed for the document can be opened, so a crash
    half way leaves only unreadable bytes and rows that a second request removes. It goes again
    at the end, which scrubs the database file once more, so the rows deleted in between are
    scrubbed too (see KeyRing.destroy).
    """
    if services.documents.status(document_id) is None:
        return False
    services.keys.destroy(document_id)
    services.files.delete(document_id)
    services.vault.delete(document_id)
    services.documents.forget(document_id)
    services.keys.destroy(document_id)
    # Only the ID is recorded: that an erasure happened, never what was in the document.
    services.documents.log_access(role, action, document_id)
    log_event(event, document_id=document_id)
    return True


def erase_by_id(services: Services, kind: Kind | str, value: str) -> int:
    """Erase every document that holds this ID. Returns how many there were."""
    try:
        kind = Kind(kind)
    except ValueError:
        kind = None
    if kind not in LINKABLE:
        # The message names no value: the request may have held a person's ID.
        raise ValueError("this kind of value does not link documents")
    found = services.documents.with_id(
        kind.value, fingerprint(services.settings.fingerprint_key, kind, value)
    )
    return sum(erase_document(services, document_id) for document_id in found)


def _expire_vault(services: Services, document_id: str) -> None:
    services.vault.delete(document_id)
    services.files.delete(document_id)  # normally gone already, but the settings may say otherwise
    services.documents.forget_file(document_id)
    services.keys.destroy(document_id)


def sweep(services: Services, now: datetime) -> SweepReport:
    settings, documents = services.settings, services.documents
    originals = 0
    for document_id in documents.made_before(now - timedelta(hours=settings.keep_originals_hours)):
        originals += services.files.delete(document_id)
    expired = documents.made_before(now - timedelta(days=settings.keep_vault_days))
    for document_id in expired:
        _expire_vault(services, document_id)
    results = 0
    if settings.keep_results_days is not None:
        # A job still queued or running is left alone, so a result is never written after it.
        # At most RESULTS_PER_SWEEP at a time, so that turning the setting on over a large
        # backlog does not hold up the worker; the next sweep takes the next ones.
        cutoff = now - timedelta(days=settings.keep_results_days)
        for document_id in documents.finished_before(cutoff, RESULTS_PER_SWEEP):
            try:
                results += erase_document(
                    services, document_id, "system", "expire", "results_expired"
                )
            except (OSError, sqlite3.Error) as error:
                # One document that cannot be erased must not stop the others; it is tried
                # again at the next sweep.
                log_event(
                    "results_expiry_failed",
                    level="warning",
                    document_id=document_id,
                    error=type(error).__name__,
                )
    if originals or expired or results:
        log_event("swept", count=originals + len(expired) + results)
    # A wipe that could not finish earlier (a reader was busy) is tried again here.
    return SweepReport(originals, len(expired), services.keys.finish_wipes(), results)
