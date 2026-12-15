"""What happens to an uploaded file: checked by its content, sealed, and queued.

The file stays in memory from the moment it arrives. It is written to disk only after it is
sealed, and its name is sealed with it, because a name can hold a person's name.
"""

import secrets
from dataclasses import dataclass

from padpp.privacy.fingerprints import file_fingerprint
from padpp.readers.sniff import sniff
from padpp.services import Services


class Refused(Exception):
    """A file that is turned away. It has a status and a code, and never a value."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Accepted:
    document_id: str
    new: bool  # False when the same file had been uploaded before


def accept(services: Services, data: bytes, name: str) -> Accepted:
    if not data:
        raise Refused(400, "empty_document")
    if len(data) > services.tools.limits.max_bytes:
        raise Refused(413, "too_large")
    if sniff(data) is None:
        raise Refused(415, "unsupported_type")

    fingerprint = file_fingerprint(services.settings.fingerprint_key, data)
    if (known := services.documents.find_by_fingerprint(fingerprint)) is not None:
        return Accepted(known, False)

    document_id = secrets.token_urlsafe(16)
    services.keys.create(document_id)
    try:
        services.files.save(document_id, data, name)
    except ValueError:
        services.files.save(document_id, data, "")  # a name that is not valid text is dropped
    services.documents.create(document_id, fingerprint)
    return Accepted(document_id, True)
