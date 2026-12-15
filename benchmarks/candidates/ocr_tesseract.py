"""Tesseract (Apache-2.0), the long-standing open-source OCR engine, through pytesseract.

It is a program that has to be installed on the machine (brew or apt), not a Python package.
Where it is not installed, `available()` says so and the benchmark records "not run".
"""

import shutil

import numpy as np
import pytesseract

from padpp.readers.base import PageWords, RawWord, ReadError

# language code -> Tesseract's name for it
NAMES = {"en": "eng", "hi": "hin", "mr": "mar", "ta": "tam", "te": "tel", "kn": "kan"}


class Engine:
    name = "Tesseract"
    licence = "Apache-2.0"
    needs_system_install = True

    def available(self) -> str | None:
        if shutil.which("tesseract") is None:
            return "not run: needs a system install"
        return None

    @property
    def languages(self) -> frozenset[str]:
        if self.available() is not None:
            return frozenset()
        installed = set(pytesseract.get_languages())
        return frozenset(code for code, name in NAMES.items() if name in installed)

    def read_words(self, image: np.ndarray, language: str) -> PageWords:
        if language not in self.languages:
            raise ReadError("unsupported_language")
        data = pytesseract.image_to_data(
            image, lang=NAMES[language], output_type=pytesseract.Output.DICT
        )
        words = []
        for i, text in enumerate(data["text"]):
            if not text.strip() or float(data["conf"][i]) < 0:
                continue
            left, top = data["left"][i], data["top"][i]
            box = (left, top, left + data["width"][i], top + data["height"][i])
            words.append(RawWord(text, box, float(data["conf"][i]) / 100))
        return PageWords(float(image.shape[1]), float(image.shape[0]), words)
