"""Names, addresses and PIN codes, found by Chitragupta PII.

An XLM-RoBERTa-large tagger trained on Indian text. It also tags IDs, but those are left to our
own ID rules, so that every layer has one job. Its weights are safetensors: numbers only, which
cannot run code when opened.
"""

import warnings
from pathlib import Path

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank, quiet_libraries
from padpp.privacy.detectors.gliner_names import windows
from padpp.setup_models import CHITRAGUPTA_FOLDER

KINDS = {"PERSON": Kind.PERSON, "ADDRESS": Kind.ADDRESS, "PINCODE": Kind.PINCODE}


def load_chitragupta(models: Path):
    """The tagger in `models`, from files only, and no code from the model's folder."""
    quiet_libraries()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from transformers import pipeline

        return pipeline(
            "token-classification",
            model=str(Path(models) / CHITRAGUPTA_FOLDER),
            aggregation_strategy="simple",
            device="cpu",
            trust_remote_code=False,
        )


class ChitraguptaNames:
    name = "chitragupta"
    rank = Rank.NAME

    def __init__(self, pipe):
        self.pipe = pipe

    def find(self, text: str, language: str) -> list[Finding]:
        found = []
        for start, piece in windows(text):
            # The same pieces as GLiNER, with line breaks as spaces, one character for one.
            flat = piece.replace("\r", " ").replace("\n", " ")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tagged = self.pipe(flat)
            for item in tagged:
                kind = KINDS.get(item["entity_group"])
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
