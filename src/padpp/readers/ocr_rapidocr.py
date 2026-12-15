"""Reads the words of a picture with RapidOCR (Apache-2.0): PaddleOCR's PP-OCRv6 models, run by
onnxruntime. Chosen by benchmarks/ocr_engines.py: see benchmarks/results/ocr_engines.md. The
others, which lost, are in benchmarks/candidates/.

RapidOCR can download its models when it is first used. The service must not, so the two files
are loaded from the models folder by their full path, and only after their fingerprints match
the ones pinned in ocr_models.py. `padpp.setup_models.ensure_models` puts them there.
"""

import numpy as np

from padpp.readers.base import PageWords, RawWord, ReadError
from padpp.readers.ocr_models import OCR_MODELS, sha256_of
from padpp.readers.quiet import silence_ocr_loggers

silence_ocr_loggers()


class Engine:
    name = "rapidocr"
    # Only the languages the models were measured on. The others (Tamil, Telugu, Hindi...) need
    # models of their own, which nothing asks for yet.
    languages = frozenset({"en"})

    def __init__(self, models_folder):
        self.models_folder = models_folder
        self._ocr = None

    def read_words(self, image: np.ndarray, language: str) -> PageWords:
        """The words of a grey picture with the box of each, in dots from the top left."""
        if language not in self.languages:
            raise ReadError("unsupported_language")
        if self._ocr is None:
            self._ocr = self._load()
        result = self._ocr(image)
        words = []
        # Each recognised line comes with its words, as RapidOCR splits them by their spacing.
        # A page with nothing on it has no text at all, and its word_results is a different shape.
        for line in () if result.txts is None else result.word_results:
            for text, score, corners in line:
                xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                words.append(RawWord(text, (min(xs), min(ys), max(xs), max(ys)), float(score)))
        return PageWords(float(image.shape[1]), float(image.shape[0]), words)

    def _load(self):
        det, rec = (self.models_folder / name for name in OCR_MODELS)
        for path in (det, rec):
            # The wrong file, or none, is a setting up mistake, not a problem with the document.
            if not path.is_file() or sha256_of(path) != OCR_MODELS[path.name][1]:
                raise ReadError("ocr_unavailable")
        from rapidocr import RapidOCR

        return RapidOCR(
            params={
                "Global.log_level": "critical",
                "Global.return_word_box": True,
                # A page at 300 dots per inch is 3,508 dots tall. The default of 2,000 shrinks it.
                "Global.max_side_len": 4000,
                # Our own turn-and-read step handles a page on its side, so this model, which
                # only turns single lines, is not needed.
                "Global.use_cls": False,
                "Det.model_path": str(det),
                "Rec.model_path": str(rec),
            }
        )
