"""PyMuPDF (AGPL-3.0 or a paid licence), built on MuPDF. Its boxes measure from the top left."""

import pymupdf

from padpp.readers.base import PageWords, RawWord


class Reader:
    name = "PyMuPDF"
    licence = "AGPL-3.0 or paid"

    def read_words(self, data: bytes) -> list[PageWords]:
        pages = []
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            for page in pdf:
                words = [
                    RawWord(text, (x0, y0, x1, y1), 1.0)
                    for x0, y0, x1, y1, text, *_ in page.get_text("words")
                ]
                pages.append(PageWords(page.rect.width, page.rect.height, words))
        return pages
