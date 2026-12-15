"""pypdfium2 (Apache-2.0 or BSD-3-Clause), built on Chrome's PDF engine.

It gives a box for each character but no words, so words are cut here: at a space, and
wherever the gap to the next character is wider than a third of the line height. The boxes
are pdfium's "loose" ones, which include the room a letter takes: the tight box of a "1" is so
narrow that the gap to the next digit looked like a space.
"""

import pypdfium2

from padpp.readers.base import PageWords, RawWord


class Reader:
    name = "pypdfium2"
    licence = "Apache-2.0 or BSD-3-Clause"

    def read_words(self, data: bytes) -> list[PageWords]:
        pages = []
        pdf = pypdfium2.PdfDocument(data)
        for page in pdf:
            width, height = page.get_size()
            text = page.get_textpage()
            pages.append(PageWords(width, height, _words(text, height)))
        return pages


def _words(text, page_height: float) -> list[RawWord]:
    words: list[RawWord] = []
    letters, box = "", None  # the word being built, and the union of its character boxes

    def finish():
        nonlocal letters, box
        if letters.strip() and box:
            words.append(RawWord(letters, box, 1.0))
        letters, box = "", None

    for i in range(text.count_chars()):
        char = text.get_text_range(i, 1)
        if not char.strip():
            finish()
            continue
        left, bottom, right, top = text.get_charbox(i, loose=True)
        # pdfium measures from the bottom left. Everything else here measures from the top.
        new = (left, page_height - top, right, page_height - bottom)
        if box:
            line_height = box[3] - box[1]
            same_row = abs((new[1] + new[3]) / 2 - (box[1] + box[3]) / 2) < line_height / 2
            if not same_row or new[0] - box[2] > line_height / 3 or new[0] < box[0]:
                finish()
        box = (
            new
            if box is None
            else (
                min(box[0], new[0]),
                min(box[1], new[1]),
                max(box[2], new[2]),
                max(box[3], new[3]),
            )
        )
        letters += char
    finish()
    return words
