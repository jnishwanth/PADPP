"""Original uploads, saved only sealed. The folder never holds a readable byte or file name."""

import os
import re
import struct
from pathlib import Path

from padpp.privacy.crypto import KeyRing, seal, unseal

# Letters, digits, dash and underscore: nothing that could point outside the folder.
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_LENGTH = struct.Struct(">I")


class OriginalGone(Exception):
    """The original was deleted (they are kept for a short time only) or never saved."""


def _utf8(text: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        pass
    # Raised outside the `except`: UnicodeEncodeError holds the text it could not encode, and
    # a copy of it would travel with the error into any log.
    raise ValueError("a file name is not valid text")


def _check_id(document_id: str) -> None:
    if not isinstance(document_id, str) or not _ID.fullmatch(document_id):
        raise ValueError("not a valid document id")


class EncryptedFiles:
    def __init__(self, folder: Path, keys: KeyRing):
        self._folder = Path(folder)
        self._keys = keys

    def _path(self, document_id: str) -> Path:
        _check_id(document_id)
        return self._folder / f"{document_id}.bin"

    @staticmethod
    def _context(document_id: str) -> str:
        return f"file:{document_id}"

    def save(self, document_id: str, data: bytes, filename: str) -> None:
        path = self._path(document_id)
        key = self._keys.get(document_id)  # no key, no file: nothing is saved unprotected
        name = _utf8(filename)
        blob = seal(key, _LENGTH.pack(len(name)) + name + data, self._context(document_id))
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Written beside the target, then renamed, so a crash never leaves half a file. The
        # temp file holds the sealed blob too, and its name is only the document id.
        temp = path.with_suffix(".tmp")
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as file:
                file.write(blob)
            os.replace(temp, path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise

    def load(self, document_id: str) -> tuple[bytes, str]:
        path = self._path(document_id)
        key = self._keys.get(document_id)
        try:
            blob = path.read_bytes()
        except FileNotFoundError:
            raise OriginalGone from None
        plain = unseal(key, blob, self._context(document_id))
        (size,) = _LENGTH.unpack_from(plain)
        end = _LENGTH.size + size
        return plain[end:], plain[_LENGTH.size : end].decode("utf-8")

    def delete(self, document_id: str) -> bool:
        """Remove the file. The key stays, because the vault still needs it. Says whether there
        was a file to remove."""
        try:
            self._path(document_id).unlink()
        except FileNotFoundError:
            return False
        return True
