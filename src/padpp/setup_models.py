"""Fetches the detector models once, then switches every library to offline.

This file and `gateway/` are the only places in `src/padpp/` allowed to reach the network. The
detectors load their models from the `models/` folder alone. After this runs, the libraries are
told never to look anything up, so a missing file is an error and not a download.

Two traps this closes:
- Presidio's own engine downloads a spaCy model when it cannot find one. We never build that
  engine: spaCy is loaded from the folder below.
- GLiNER's loader may fetch the tokenizer of the model it was built on. GLiNER PII ships its
  tokenizer and its settings, so everything is in its folder, and a test loads it offline with
  an empty cache to prove it.
"""

import hashlib
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

# The spaCy model, as a wheel on GitHub. We read it as a zip and take only its data, so the
# wheel's Python code is never installed or run.
SPACY_FOLDER = "en_core_web_lg-3.8.0"
SPACY_URL = (
    "https://github.com/explosion/spacy-models/releases/download/"
    "en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl"
)
SPACY_SHA256 = "293e9547a655b25499198ab15a525b05b9407a75f10255e405e8c3854329ab63"

GLINER_FOLDER = "gliner-pii-large-v1.0"
GLINER_REPO = "knowledgator/gliner-pii-large-v1.0"
GLINER_REVISION = "f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9"
# The ONNX copies are another 1.8 GB that we do not use.
GLINER_FILES = ["*.json", "pytorch_model.bin"]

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
    try:
        for name, fetch in ((SPACY_FOLDER, _fetch_spacy), (GLINER_FOLDER, _fetch_gliner)):
            _ensure(folder / name, name, fetch)
    finally:
        _go_offline()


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


def _download(url: str, to: Path) -> None:
    if not url.startswith("https://"):
        raise ValueError("only https")
    with urllib.request.urlopen(url, timeout=120) as reply, to.open("wb") as file:
        shutil.copyfileobj(reply, file)


def _fetch_spacy(target: Path) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        wheel = Path(scratch) / "model.whl"
        _download(SPACY_URL, wheel)
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != SPACY_SHA256:
            raise ValueError("checksum")
        prefix = f"en_core_web_lg/{SPACY_FOLDER}/"
        target.mkdir(parents=True)
        root = target.resolve()
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.infolist():
                if not member.filename.startswith(prefix) or member.is_dir():
                    continue
                destination = (root / member.filename[len(prefix) :]).resolve()
                if not destination.is_relative_to(root):
                    continue  # a name with ".." in it
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, destination.open("wb") as file:
                    shutil.copyfileobj(source, file)


def _fetch_gliner(target: Path) -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(
        GLINER_REPO,
        revision=GLINER_REVISION,
        local_dir=target,
        allow_patterns=GLINER_FILES,
    )
