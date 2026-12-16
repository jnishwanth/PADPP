"""Keeps what a PDF library says about a document from being printed.

pdfminer logs warnings that quote the file, such as "Cannot set non-stroke color:
/'Lakshmikanth' is an invalid float value". With no logging set up, Python prints those to
standard error. A name from a document must never reach a log or a screen (DECISIONS.md, "Rules
the code enforces", rule 2), so the loggers of the libraries that read PDFs are raised above any
warning.
"""

import logging
import os
import sys

_LIBRARIES = ("pdfminer", "pdfplumber", "pypdfium2")
# OCR libraries log what they read and where their files are.
_OCR_LIBRARIES = ("RapidOCR", "rapidocr", "onnxruntime")


def silence_pdf_loggers() -> None:
    """For any path that reads a PDF in this process."""
    _silence(_LIBRARIES)


def silence_ocr_loggers() -> None:
    """For any path that runs OCR in this process."""
    _silence(_OCR_LIBRARIES)


def _silence(names: tuple[str, ...]) -> None:
    for name in names:
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False
        logger.addHandler(logging.NullHandler())


def silence_this_process() -> None:
    """For the child that reads a PDF: no log line, and nothing on standard output or error,
    whichever library writes it, even a C library writing to the file descriptor."""
    logging.disable(logging.CRITICAL)
    silence_pdf_loggers()
    nowhere = os.open(os.devnull, os.O_WRONLY)
    for descriptor in (1, 2):
        os.dup2(nowhere, descriptor)
    sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115 - kept for the life of the process
