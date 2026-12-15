"""What every detector looks like, and how loud the libraries behind them may be."""

import logging
import os
import warnings
from enum import IntEnum
from typing import Protocol

from padpp.models import Finding

# torch's distributed code logs a note when it is imported, through a handler of torch's own on
# standard error: "Redirects are currently not supported in MacOs". It is not JSON (OBS-1) and
# says nothing about a document. This file is imported before torch is, and the level of a
# logger that is set before the import survives it.
logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").setLevel(logging.CRITICAL)
# A progress bar is not a JSON line either (OBS-1). The download library reads this when it is
# imported, which is why it is set here and not by calling it (only setup_models.py may import it).
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")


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
