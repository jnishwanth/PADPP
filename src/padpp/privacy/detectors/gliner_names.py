"""Names and addresses, found by GLiNER PII.

Given a whole deed at once it missed 15% of names and most of each address, so the text goes in
short overlapping pieces.
"""

import warnings
from pathlib import Path

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank, quiet_libraries
from padpp.setup_models import GLINER_FOLDER

PIECE = 1200
STEP = 800  # the pieces overlap by 400, so a value cut at one edge is whole in the next
LABELS = ["name", "location address"]
KINDS = {"name": Kind.PERSON, "location address": Kind.ADDRESS}
THRESHOLD = 0.3


def windows(text: str) -> list[tuple[int, str]]:
    """The pieces of the text, each with where it starts. The last one ends where the text does."""
    pieces = []
    for start in range(0, len(text), STEP):
        pieces.append((start, text[start : start + PIECE]))
        if start + PIECE >= len(text):
            break
    return pieces


def load_gliner(models: Path):
    """The GLiNER model in `models`, from files only. It reads its weights in safe mode (numbers
    only), because the file format it ships in can otherwise run code when opened."""
    quiet_libraries()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from gliner import GLiNER

        return GLiNER.from_pretrained(str(Path(models) / GLINER_FOLDER), local_files_only=True)


class GlinerNames:
    name = "gliner"
    rank = Rank.NAME

    def __init__(self, model):
        self.model = model

    def find(self, text: str, language: str) -> list[Finding]:
        found = []
        for start, piece in windows(text):
            # A line break is a space to the model, so a name split by one is still one name.
            # One character for one, so a place in the piece is a place in the text.
            flat = piece.replace("\r", " ").replace("\n", " ")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                entities = self.model.predict_entities(flat, LABELS, threshold=THRESHOLD)
            for item in entities:
                kind = KINDS.get(item["label"])
                if kind:
                    found.append(
                        Finding(
                            kind,
                            start + item["start"],
                            start + item["end"],
                            Source.local_model,
                            float(item["score"]),
                        )
                    )
        return sorted(found, key=lambda f: (f.start, f.end))
