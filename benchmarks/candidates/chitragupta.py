"""Chitragupta PII (Apache-2.0), an XLM-RoBERTa-large tagger for Indian text.

Used for its names and addresses only: the ID shapes are found by our own rules in every
candidate, so asking Chitragupta for IDs would measure nothing. Its pin is the revision whose
files were read on 15 Dec 2026.
"""

import warnings
from pathlib import Path

from padpp.privacy.detectors.base import quiet_libraries
from padpp.privacy.detectors.gliner_names import windows

REPO = "LatentAILabs/chitragupta-pii-indic"
REVISION = "ad42bdadf9f4ec9884c4bdbf3c1b710ee52aa795"
GROUPS = {"PERSON", "ADDRESS", "PINCODE"}


class Chitragupta:
    name = "chitragupta"

    def __init__(self, models: Path):
        from huggingface_hub import snapshot_download

        folder = Path(models) / "chitragupta-pii-indic"
        snapshot_download(
            REPO,
            revision=REVISION,
            local_dir=folder,
            allow_patterns=["*.json", "model.safetensors"],
        )
        quiet_libraries()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from transformers import pipeline

            self.pipe = pipeline(
                "token-classification",
                model=str(folder),
                aggregation_strategy="simple",
                device="cpu",
            )

    def find(self, text: str) -> list[tuple[int, int]]:
        spans = []
        for start, piece in windows(text):
            flat = piece.replace("\r", " ").replace("\n", " ")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                for item in self.pipe(flat):
                    if item["entity_group"] in GROUPS:
                        spans.append((start + item["start"], start + item["end"]))
        return spans
