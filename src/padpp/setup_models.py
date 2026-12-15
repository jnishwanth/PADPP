"""Fetches the model files the service needs, once, before it accepts a document.

This is the one file outside the gateway that may use the network (AGENTS.md, rule 3). The
service itself loads models from the models folder only and never downloads at run time.

Every file is pinned (see readers/ocr_models.py for the list): a file that is changed on the
server, or damaged on the way, is refused.

Task 10 adds the detector models to this file.
"""

import hashlib
import urllib.request
from pathlib import Path

from padpp.readers.ocr_models import OCR_MODELS, sha256_of

# More than any of these files, so a wrong answer cannot fill the disk.
_MAX_BYTES = 200 * 1024 * 1024


def fetch_ocr_models(folder: Path) -> None:
    """Put each OCR model in the folder unless it is there and its fingerprint matches."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, (address, wanted) in OCR_MODELS.items():
        target = folder / name
        if target.exists() and sha256_of(target) == wanted:
            continue
        part = target.with_suffix(".part")
        with urllib.request.urlopen(address, timeout=120) as reply:
            data = reply.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES or hashlib.sha256(data).hexdigest() != wanted:
            raise RuntimeError(f"{name} is not the file that was expected")
        part.write_bytes(data)
        part.replace(target)


def ensure_models(folder: Path) -> None:
    fetch_ocr_models(folder)
