"""Reads the words of a digital PDF with pdfplumber (MIT licence).

Chosen by benchmarks/pdf_readers.py: see benchmarks/results/pdf_readers.md. The other
candidates, which lost, are in benchmarks/candidates/.
"""

import io

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from padpp.readers.base import PageWords, RawWord, ReadError
from padpp.readers.quiet import silence_pdf_loggers

silence_pdf_loggers()


class Reader:
    name = "pdfplumber"

    def __init__(self, max_pages: int):
        self.max_pages = max_pages

    def read_words(self, data: bytes) -> list[PageWords]:
        # Every failure becomes one of our codes with `from None`. A library's message may
        # quote the document, and a chained error would carry it into a log.
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if len(pdf.pages) > self.max_pages:
                    raise ReadError("too_many_pages")
                return [_words(page) for page in pdf.pages]
        except ReadError:
            raise
        except PdfminerException as error:
            if any(isinstance(part, PDFPasswordIncorrect) for part in error.args):
                raise ReadError("password_protected") from None
            raise ReadError("damaged_file") from None
        except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
            raise ReadError("damaged_file") from None


def _words(page) -> PageWords:
    words = [
        RawWord(w["text"], (w["x0"], w["top"], w["x1"], w["bottom"]), 1.0)
        for w in page.extract_words()
    ]
    return PageWords(float(page.width), float(page.height), words)
