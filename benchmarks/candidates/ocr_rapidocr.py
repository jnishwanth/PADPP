"""RapidOCR (Apache-2.0): PaddleOCR's models, run with onnxruntime.

English is read by the models that come inside the Python package. The Indian languages need
their own recognition models, which RapidOCR downloads the first time. That is fine here, in a
benchmark. The service gets them from the models folder instead.
"""

import numpy as np
from rapidocr import EngineType, LangDet, LangRec, ModelType, OCRVersion, RapidOCR

from padpp.readers.base import PageWords, RawWord, ReadError

# The same settings as the service (readers/ocr_rapidocr.py), so that the benchmark measures what
# ships: no line classifier, a detector shown 2,000 dots, one line recognised at a time. Benchmark
# pages are A4 at 300 dpi, the size the service shrinks larger pages to, so no shrinking is needed.
from padpp.readers.ocr_rapidocr import MAX_SIDE, REC_BATCH

# language code -> (recognition model language, the PaddleOCR version that has it)
MODELS = {
    "hi": (LangRec.DEVANAGARI, OCRVersion.PPOCRV5),
    "mr": (LangRec.DEVANAGARI, OCRVersion.PPOCRV5),
    "ta": (LangRec.TA, OCRVersion.PPOCRV5),
    "te": (LangRec.TE, OCRVersion.PPOCRV5),
    "kn": (LangRec.KA, OCRVersion.PPOCRV4),
}


class Engine:
    name = "RapidOCR"
    licence = "Apache-2.0"
    needs_system_install = False
    languages = frozenset({"en", *MODELS})

    def __init__(self):
        self._loaded: dict[str, RapidOCR] = {}

    def available(self) -> str | None:
        """Why this cannot run here, or None."""
        return None

    def read_words(self, image: np.ndarray, language: str) -> PageWords:
        if language not in self.languages:
            raise ReadError("unsupported_language")
        if language not in self._loaded:
            self._loaded[language] = RapidOCR(params=_params(language))
        result = self._loaded[language](image)
        words = []
        for line in result.word_results or ():
            for text, score, corners in line:
                xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                words.append(RawWord(text, (min(xs), min(ys), max(xs), max(ys)), float(score)))
        return PageWords(float(image.shape[1]), float(image.shape[0]), words)


def _params(language: str) -> dict:
    params = {
        "Global.log_level": "critical",
        "Global.return_word_box": True,
        "Global.max_side_len": MAX_SIDE,
        "Global.use_cls": False,
        "Rec.rec_batch_num": REC_BATCH,
        "Det.engine_type": EngineType.ONNXRUNTIME,
    }
    if language in MODELS:
        lang, version = MODELS[language]
        params |= {
            "Rec.lang_type": lang,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.ocr_version": version,
            "Det.lang_type": LangDet.MULTI,
            "Det.model_type": ModelType.MOBILE,
            "Det.ocr_version": version,
        }
    return params
