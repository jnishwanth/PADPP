"""Tests that read a scan need the OCR models. They are not in git: `uv run padpp` fetches them
into the models folder. Without them such a test is skipped with a reason, not failed, and the
requirement report shows it as not checked."""

import os
from pathlib import Path

import pytest

from padpp.readers.ocr_models import OCR_MODELS
from tests.plugin import FAST, REPO

MODELS = Path(os.environ.get("PADPP_MODELS_FOLDER", REPO / "models"))
_PICTURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"II*\x00", b"MM\x00*")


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


def fast_run() -> bool:
    """`pytest --fast`: the detector models count as absent, so the slow tests that load them skip."""
    return os.environ.get(FAST) == "1"


def why_no_detector_models(folder: Path = MODELS) -> str:
    if fast_run():
        return "skipped by --fast: this test loads the detector models"
    return (
        f"detector models not downloaded (none in {folder}): run `uv run padpp` once (about 4.1 GB)"
    )


def have_detector_models(folder: Path = MODELS) -> bool:
    """Whether the models folder holds a detector model. The folder may hold only the OCR files
    (a machine too small to load the detectors), and then tests that need a detector skip."""
    return not fast_run() and any(path.is_dir() for path in folder.glob("*"))


def skip_without_detector_models(folder: Path = MODELS) -> None:
    """Skip the test, with what to do, when no detector model is downloaded. With any there (even
    a half-filled folder) it does nothing: that is the failure the tests exist to show."""
    if not have_detector_models(folder):
        pytest.skip(why_no_detector_models(folder))


def skip_if_no_detector_models(get_finder, folder: Path = MODELS):
    """`get_finder` of a service, but a test that asks for the finder (as the worker does at the
    first document it reads) is skipped when no detector model is downloaded. A test that never
    reaches the finder still runs."""

    def get():
        skip_without_detector_models(folder)
        return get_finder()

    return get
