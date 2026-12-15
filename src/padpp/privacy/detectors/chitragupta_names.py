"""Names, addresses and IDs, found by Chitragupta PII.

An XLM-RoBERTa-large tagger trained on Indian text. We hide anything any layer finds, so every
tag it gives is kept, IDs included: it finds card, bank account and UPI numbers that our own
ID rules do not know. Its weights are safetensors: numbers only, which cannot run code when
opened.
"""

import warnings
from pathlib import Path

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank, quiet_libraries
from padpp.privacy.detectors.gliner_names import split_to_fit, windows
from padpp.setup_models import CHITRAGUPTA_FOLDER

# The model's own tag names, and what each is hidden as. A number with no kind of its own is a
# NUMBER and a code is a CODE, as for the safety net. A tag that is not here (the model may gain
# one) is hidden as a CODE: never dropped.
KINDS = {
    "PERSON": Kind.PERSON,
    "ADDRESS": Kind.ADDRESS,
    "PINCODE": Kind.PINCODE,
    "PHONE": Kind.PHONE,
    "EMAIL": Kind.EMAIL,
    "AADHAAR": Kind.AADHAAR,
    "PAN": Kind.PAN,
    "GSTIN": Kind.GSTIN,
    "IFSC": Kind.IFSC,
    "BANK_ACCOUNT": Kind.NUMBER,
    "CARD_NUMBER": Kind.NUMBER,
    "DOB": Kind.NUMBER,
}
UNLISTED = Kind.CODE
# The model reads 512 tokens, the two special ones included, and drops the rest without a word.
# Dense or noisy text reached 520 tokens in 1,200 characters.
MAX_TOKENS = 512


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

    def __init__(self, pipe, limit: int | None = MAX_TOKENS):
        self.pipe = pipe
        tokenizer = getattr(pipe, "tokenizer", None)
        self.fits = (
            (lambda piece: len(tokenizer(piece)["input_ids"]) <= limit)
            if limit and tokenizer
            else (lambda piece: True)
        )

    def find(self, text: str, language: str) -> list[Finding]:
        found = []
        pieces = [part for window in windows(text) for part in split_to_fit(*window, self.fits)]
        for start, piece in pieces:
            # The same pieces as GLiNER, with line breaks as spaces, one character for one.
            flat = piece.replace("\r", " ").replace("\n", " ")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tagged = self.pipe(flat)
            for item in tagged:
                found.append(
                    Finding(
                        KINDS.get(item["entity_group"], UNLISTED),
                        start + item["start"],
                        start + item["end"],
                        Source.local_model,
                        float(item["score"]),
                    )
                )
        return sorted(found, key=lambda f: (f.start, f.end))
