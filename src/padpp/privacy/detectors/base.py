"""What every detector looks like, and how loud the libraries behind them may be."""

import logging
import os
import warnings
from enum import IntEnum
from typing import Protocol

from padpp.models import Finding


class Rank(IntEnum):
    """Which layer a finding comes from. When findings overlap, the lower number gives the kind.

    A person's ID says more than a guess about a name, so IDs come first. A value the rules
    already read is next, then a word that gives it away ("S/o"), then a model's guess.
    """

    ID = 0
    KNOWN = 1
    CONTEXT = 2
    NAME = 3
    # Not a detector: a long number or a code that no layer explained. It gives way to all.
    LEFTOVER = 4


class DetectorFailed(RuntimeError):
    """A detector raised. The message names the detector and never what it was reading: a
    library's own message can quote the text."""


class Detector(Protocol):
    name: str
    rank: Rank

    def find(self, text: str, language: str) -> list[Finding]: ...


# Libraries that log or warn while they run. A message from one could quote the text it was
# working on, and a log may never hold a personal value, so none may speak.
_NOISY = ("transformers", "gliner", "presidio-analyzer", "spacy", "torch", "huggingface_hub")


def quiet_libraries() -> None:
    for name in _NOISY:
        logging.getLogger(name).setLevel(logging.CRITICAL)
    from transformers.utils import logging as transformers_logging

    transformers_logging.disable_progress_bar()  # "Loading weights", drawn by tqdm
    # Tokenizers starts threads, then warns about them when the process forks.
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    for category in (FutureWarning, DeprecationWarning, UserWarning):
        warnings.filterwarnings(
            "ignore",
            category=category,
            module=r"(torch|transformers|gliner|spacy|thinc|presidio_analyzer)(\.|$)",
        )
