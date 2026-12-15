"""People and places, found by spaCy's English model. A second opinion beside GLiNER."""

import warnings
from pathlib import Path

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank, quiet_libraries
from padpp.setup_models import SPACY_FOLDER

# spaCy's own names for what it found. Companies, dates and the rest are not personal.
KINDS = {"PERSON": Kind.PERSON, "GPE": Kind.PLACE, "LOC": Kind.PLACE, "FAC": Kind.PLACE}
# What the model's own score cannot say, since spaCy gives none. Lower than GLiNER's usual.
SCORE = 0.85


def load_spacy(models: Path):
    """spaCy's English model from the folder. Only the parts that find entities are loaded."""
    quiet_libraries()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import spacy

        return spacy.load(
            str(Path(models) / SPACY_FOLDER),
            exclude=["parser", "lemmatizer", "attribute_ruler", "senter", "tagger"],
        )


class SpacyNames:
    name = "spacy"
    rank = Rank.NAME

    def __init__(self, nlp):
        self.nlp = nlp

    def find(self, text: str, language: str) -> list[Finding]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            document = self.nlp(text)
        return [
            Finding(KINDS[span.label_], span.start_char, span.end_char, Source.local_model, SCORE)
            for span in document.ents
            if span.label_ in KINDS
        ]
