"""docTR (Apache-2.0), Mindee's OCR library, run with PyTorch on the processor.

Its pre-trained models read Latin letters. It downloads them the first time, which is fine in a
benchmark.
"""

import numpy as np
from doctr.models import ocr_predictor

from padpp.readers.base import PageWords, RawWord, ReadError


class Engine:
    name = "docTR"
    licence = "Apache-2.0"
    needs_system_install = False
    # Every language is tried in the benchmark, so that "supported" is measured, not assumed.
    languages = frozenset({"en", "hi", "mr", "ta", "te", "kn"})

    def __init__(self):
        self._predictor = None

    def available(self) -> str | None:
        return None

    def read_words(self, image: np.ndarray, language: str) -> PageWords:
        if language not in self.languages:
            raise ReadError("unsupported_language")
        if self._predictor is None:
            self._predictor = ocr_predictor(pretrained=True)
        height, width = image.shape[:2]
        rgb = np.repeat(image[:, :, None], 3, axis=2)
        page = self._predictor([rgb]).pages[0]
        words = []
        for block in page.blocks:
            for line in block.lines:
                for word in line.words:
                    (x0, y0), (x1, y1) = word.geometry
                    box = (x0 * width, y0 * height, x1 * width, y1 * height)
                    words.append(RawWord(word.value, box, float(word.confidence)))
        return PageWords(float(width), float(height), words)
