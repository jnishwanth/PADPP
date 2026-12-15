"""What a GET returns for a document: its status, or its result, with real values if asked."""

from cryptography.exceptions import InvalidTag

from padpp.logs import log_event
from padpp.privacy.crypto import KeyGone
from padpp.results import Result, rehydrate
from padpp.services import Services


class VaultUnreadable(Exception):
    """The vault entries could not be opened with the document's own key."""


class VaultExpired(Exception):
    """The document's key is gone, so its real values can never be restored."""


def load_document(services: Services, document_id: str, real_values_for: str | None) -> dict | None:
    """None when there is no such document. `real_values_for` is the role of a user who may see
    real values and asked to, and is recorded; for anyone else it is None."""
    documents = services.documents
    status = documents.status(document_id)
    if status is None:
        return None
    if status == "failed":
        return {
            "document_id": document_id,
            "status": "failed",
            "error": documents.error(document_id),
        }
    stored = documents.load_result(document_id) if status == "completed" else None
    if stored is None:
        return {"document_id": document_id, "status": status}
    result = Result.from_json(stored)
    if real_values_for is None:
        return result.to_json()
    try:
        originals = services.vault.load(document_id)
    except KeyGone:
        raise VaultExpired from None  # its time was up, or it was erased: the key is destroyed
    except InvalidTag:
        raise VaultUnreadable from None
    # Logged only now that the values are being handed over: a refused request shows nothing.
    documents.log_access(real_values_for, "rehydrate", document_id)
    log_event("rehydrate", document_id=document_id, role=real_values_for)
    return rehydrate(result, originals).to_json()
