"""IDs by their shape: the checks of values/ids.py, as a layer of the finder."""

from padpp.languages import get_language
from padpp.models import Finding
from padpp.privacy.detectors.base import Rank
from padpp.values.ids import find_ids


class IdShapes:
    name = "id_shapes"
    rank = Rank.ID

    def find(self, text: str, language: str) -> list[Finding]:
        try:
            words = get_language(language)
        except KeyError:
            words = get_language("en")
        return find_ids(text, words)
