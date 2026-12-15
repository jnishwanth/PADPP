"""IDs by their shape: the checks of values/ids.py, as a layer of the finder."""

from pathlib import Path

from padpp.languages import get_language
from padpp.models import Finding
from padpp.privacy.detectors.base import Rank
from padpp.values.ids import find_ids


class IdShapes:
    name = "id_shapes"
    rank = Rank.ID

    def __init__(self, languages: Path | None = None):
        # The folder of language files the service was given. None is the one beside the code.
        self.languages = languages

    def find(self, text: str, language: str) -> list[Finding]:
        try:
            words = get_language(language, self.languages)
        except KeyError:
            words = get_language("en", self.languages)
        return find_ids(text, words)
