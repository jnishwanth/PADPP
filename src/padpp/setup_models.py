"""Fetches the detector models and the OCR models once, then switches every library to offline.

This file and `gateway/` are the only places in `src/padpp/` allowed to reach the network. The
detectors load their models from the `models/` folder alone. After this runs, the libraries are
told never to look anything up, so a missing file is an error and not a download.

Two traps this closes:
- Presidio's own engine downloads a spaCy model when it cannot find one. We never build that
  engine (spaCy lost the benchmark), so there is nothing to download.
- A loader may fetch the tokenizer or settings of the model it was built on. Both models ship
  everything they need in their own folder, and a test loads each offline with an empty cache
  to prove it.
"""

import hashlib
import os
import shutil
import urllib.request
from pathlib import Path

from padpp.readers.ocr_models import OCR_MODELS, sha256_of

GLINER_FOLDER = "gliner-pii-large-v1.0"
GLINER_REPO = "knowledgator/gliner-pii-large-v1.0"
GLINER_REVISION = "f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9"
# The ONNX copies are another 1.8 GB that we do not use.
GLINER_FILES = ["*.json", "pytorch_model.bin"]

# Only its settings, tokenizer and weights. The repository also holds Python files, which we
# never download, so none of its code can run here.
CHITRAGUPTA_FOLDER = "chitragupta-pii-indic"
CHITRAGUPTA_REPO = "LatentAILabs/chitragupta-pii-indic"
CHITRAGUPTA_REVISION = "ad42bdadf9f4ec9884c4bdbf3c1b710ee52aa795"
CHITRAGUPTA_FILES = ["*.json", "model.safetensors"]

# More than any of the OCR files, so a wrong answer cannot fill the disk.
_MAX_BYTES = 200 * 1024 * 1024
OCR_NAME = "the OCR models"

# Written last. A folder without it may hold half a download, and is fetched again.
DONE = ".complete"


class ModelsUnavailable(RuntimeError):
    """A model could not be fetched. The message says which, and never why: a library's own
    message can quote what it was doing."""


def ensure_models(folder: Path) -> None:
    """Fetch what is missing into `folder`, then set offline mode. Raises ModelsUnavailable.

    Offline mode is set even when a fetch fails: the service goes on without the models, and it
    must not then try to look them up on its own.
    """
    folder = Path(folder)
    failed = []
    # A progress bar is not a JSON line (OBS-1).
    from huggingface_hub.utils import disable_progress_bars

    disable_progress_bars()
    try:
        # Every model is tried even when an earlier one fails: one that did arrive is one less
        # to fetch next time.
        for name, fetch in (
            (GLINER_FOLDER, _fetch_gliner),
            (CHITRAGUPTA_FOLDER, _fetch_chitragupta),
        ):
            try:
                _ensure(folder / name, name, fetch)
            except ModelsUnavailable:
                failed.append(name)
        try:
            fetch_ocr_models(folder)
        except Exception:  # noqa: BLE001  any failure, and none of its message
            failed.append(OCR_NAME)
    finally:
        _go_offline()
    if failed:
        raise ModelsUnavailable(f"could not fetch {', '.join(failed)}")


def _ensure(target: Path, name: str, fetch) -> None:
    if (target / DONE).exists():
        return
    shutil.rmtree(target, ignore_errors=True)
    try:
        fetch(target)
    except Exception:  # noqa: BLE001  any failure, and none of its message
        shutil.rmtree(target, ignore_errors=True)
        raise ModelsUnavailable(f"could not fetch {name}") from None
    (target / DONE).write_text("ok\n")


def _go_offline() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    # huggingface_hub read its settings when it was imported, which may be earlier than this.
    from huggingface_hub import constants

    constants.HF_HUB_OFFLINE = True


def _fetch_gliner(target: Path) -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(
        GLINER_REPO,
        revision=GLINER_REVISION,
        local_dir=target,
        allow_patterns=GLINER_FILES,
    )


def _fetch_chitragupta(target: Path) -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(
        CHITRAGUPTA_REPO,
        revision=CHITRAGUPTA_REVISION,
        local_dir=target,
        allow_patterns=CHITRAGUPTA_FILES,
    )


def fetch_ocr_models(folder: Path) -> None:
    """Put each OCR model in the folder unless it is there and its fingerprint matches (SHA-256,
    from readers/ocr_models.py). A download that does not match is thrown away."""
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
