"""Names and addresses, found by GLiNER PII.

Given a whole deed at once it missed 15% of names and most of each address, so the text goes in
short overlapping pieces.
"""

import re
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


# How far two halves of a piece that was cut again reach into each other, so that a name cut at
# the edge of one is whole in the other.
OVERLAP = 80


def split_to_fit(start: int, piece: str, fits) -> list[tuple[int, str]]:
    """The piece as it is if `fits(piece)`, otherwise two overlapping halves, each cut again if it
    still does not fit. A model reads only what is within its limit and drops the rest without a
    word, so a piece over the limit is never given to it. Each part comes with where it starts."""
    if len(piece) <= 1 or fits(piece):
        return [(start, piece)]
    middle = len(piece) // 2
    # Near the middle and at a space, so both halves are clearly shorter than the piece.
    cut = piece.rfind(" ", middle // 2, middle)
    cut = middle if cut < 0 else cut
    # Both halves must be shorter than the piece, or the cutting never ends: cut inside it
    # (at least one character on each side) and keep the overlap within what is left.
    cut = min(max(cut, 1), len(piece) - 1)
    overlap = min(OVERLAP, middle // 4, cut - 1, len(piece) - cut - 1)
    left, right = piece[: cut + overlap], piece[cut - overlap :]
    return [
        *split_to_fit(start, left, fits),
        *split_to_fit(start + cut - overlap, right, fits),
    ]


# GLiNER's own splitter: a word, or one mark of punctuation. Counted so, a piece is never over
# the limit by its reckoning.
_GLINER_WORD = re.compile(r"\w+(?:[-_]\w+)*|\S")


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
        # The model reads this many words of a piece and drops the rest. A stand-in with no
        # config has no limit.
        limit = getattr(getattr(model, "config", None), "max_len", None)
        self.fits = (
            (lambda piece: len(_GLINER_WORD.findall(piece)) <= limit)
            if limit
            else (lambda piece: True)
        )

    def find(self, text: str, language: str) -> list[Finding]:
        found = []
        pieces = [part for window in windows(text) for part in split_to_fit(*window, self.fits)]
        for start, piece in pieces:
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
