"""Tests that read a scan need the OCR models. They are not in git: `uv run padpp` fetches them
into the models folder. Without them such a test is skipped with a reason, not failed, and the
requirement report shows it as not checked."""

import os
from pathlib import Path

import pytest

from padpp.readers.ocr_models import OCR_MODELS
from tests.plugin import REPO

MODELS = Path(os.environ.get("PADPP_MODELS_FOLDER", REPO / "models"))
_PICTURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def have_ocr_models() -> bool:
    return all((MODELS / name).is_file() for name in OCR_MODELS)


def skip_without_ocr_models() -> None:
    if not have_ocr_models():
        pytest.skip(f"the OCR models are not in {MODELS}. Run `uv run padpp` once to fetch them.")


def needs_ocr(data: bytes) -> bool:
    """Whether the service has to read this file with OCR: a picture, or a PDF with a page that
    has no text of its own. A file that is not a readable PDF needs none."""
    if data.startswith(_PICTURES):
        return True
    if not data.lstrip().startswith(b"%PDF"):
        return False
    import pypdfium2

    try:
        pages = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError:
        # A damaged PDF cannot be read at all, with OCR or without: the service fails it at once.
        return False
    return any(
        sum(c.isalnum() for c in page.get_textpage().get_text_range()) < 20 for page in pages
    )


def have_detector_models() -> bool:
    """Whether the models folder holds a detector model. The folder may hold only the OCR files
    (a machine too small to load the detectors), and then tests that need a detector skip."""
    return any(path.is_dir() for path in MODELS.glob("*"))
