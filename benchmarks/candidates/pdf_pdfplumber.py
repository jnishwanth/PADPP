"""pdfplumber (MIT), built on pdfminer.six. Its boxes already measure from the top left."""

import io

import pdfplumber

from padpp.readers.base import PageWords, RawWord


class Reader:
    name = "pdfplumber"
    licence = "MIT"

    def read_words(self, data: bytes) -> list[PageWords]:
        pages = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                words = [
                    RawWord(w["text"], (w["x0"], w["top"], w["x1"], w["bottom"]), 1.0)
                    for w in page.extract_words()
                ]
                pages.append(PageWords(float(page.width), float(page.height), words))
        return pages
