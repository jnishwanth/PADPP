"""Fetches the model files the service needs, once, before it accepts a document.

This is the one file outside the gateway that may use the network (AGENTS.md, rule 3). The
service itself loads models from the models folder only and never downloads at run time.

Every file is pinned: the address names a release, and the file is accepted only if its
SHA-256 (a fingerprint of the file's bytes) is the one written here. A file that is changed on
the server, or damaged on the way, is refused.

Task 10 adds the detector models to this file.
"""

import hashlib
import urllib.request
from pathlib import Path

# RapidOCR's release v3.10.0 on ModelScope, which is where RapidOCR itself fetches from. The
# files are PaddleOCR's PP-OCRv6 "small" models, converted to ONNX. They read English and many
# other Latin-script languages.
_RELEASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6"
OCR_MODELS = {
    "PP-OCRv6_det_small.onnx": (
        f"{_RELEASE}/det/PP-OCRv6_det_small.onnx",
        "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    ),
    "PP-OCRv6_rec_small.onnx": (
        f"{_RELEASE}/rec/PP-OCRv6_rec_small.onnx",
        "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    ),
}
_MAX_BYTES = (
    200 * 1024 * 1024
)  # more than any of these files, so a wrong answer cannot fill the disk


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
