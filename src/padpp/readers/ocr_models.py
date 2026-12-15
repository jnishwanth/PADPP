"""The OCR model files the service needs, and how to check them. No network code lives here.

This is a file of its own so that the reader can know which files to load and check them
without importing `setup_models.py`, the one place outside the gateway that may use the network.

Every file is pinned: the address names a release, and the file is accepted only if its SHA-256
(a fingerprint of its bytes) is the one written here.
"""

import hashlib
from pathlib import Path

# RapidOCR's release v3.10.0 on ModelScope, which is where RapidOCR itself fetches from. The
# files are PaddleOCR's PP-OCRv6 "small" models, converted to ONNX. They read English and many
# other Latin-script languages.
_RELEASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6"
# file name -> (address, SHA-256)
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


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
