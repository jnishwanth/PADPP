"""spaCy's English model (en_core_web_lg 3.8.0, MIT): people and places.

A loser: it is here and not in `src/` because the service does not use it. It is fetched by
`load_spacy` itself, as a wheel from GitHub that is read as a zip, so its code is never run.
"""

import hashlib
import shutil
import tempfile
import urllib.request
import warnings
import zipfile
from pathlib import Path

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import quiet_libraries
from padpp.privacy.detectors.gliner_names import windows

FOLDER = "en_core_web_lg-3.8.0"
URL = (
    "https://github.com/explosion/spacy-models/releases/download/"
    "en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl"
)
SHA256 = "293e9547a655b25499198ab15a525b05b9407a75f10255e405e8c3854329ab63"
# spaCy's own names for what it found. Companies, dates and the rest are not personal.
KINDS = {"PERSON": Kind.PERSON, "GPE": Kind.PLACE, "LOC": Kind.PLACE, "FAC": Kind.PLACE}
SCORE = 0.85  # spaCy gives none


def fetch(target: Path) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        wheel = Path(scratch) / "model.whl"
        with urllib.request.urlopen(URL, timeout=120) as reply, wheel.open("wb") as file:
            shutil.copyfileobj(reply, file)
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != SHA256:
            raise ValueError("the wheel is not the one pinned")
        prefix = f"en_core_web_lg/{FOLDER}/"
        root = target.resolve()
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.infolist():
                if not member.filename.startswith(prefix) or member.is_dir():
                    continue
                destination = (root / member.filename[len(prefix) :]).resolve()
                if destination.is_relative_to(root):
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.read(member))


def load_spacy(models: Path):
    folder = Path(models) / FOLDER
    if not folder.exists():
        fetch(folder)
    quiet_libraries()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import spacy

        return spacy.load(
            str(folder), exclude=["parser", "lemmatizer", "attribute_ruler", "senter", "tagger"]
        )


class SpacyNames:
    name = "spacy"

    def __init__(self, nlp):
        self.nlp = nlp

    def find(self, text: str, language: str) -> list[Finding]:
        # The pieces of the benchmark's rule: 1,200 characters, 800 apart, line breaks as spaces.
        found = []
        for start, piece in windows(text):
            flat = piece.replace("\r", " ").replace("\n", " ")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                document = self.nlp(flat)
            found += [
                Finding(
                    KINDS[span.label_],
                    start + span.start_char,
                    start + span.end_char,
                    Source.local_model,
                    SCORE,
                )
                for span in document.ents
                if span.label_ in KINDS
            ]
        return found
