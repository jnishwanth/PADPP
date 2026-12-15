"""The OCR models come from the models folder only, and only if they are the pinned files."""

import io
import shutil
import urllib.request

import numpy as np
import pytest

from padpp import setup_models
from padpp.readers import ocr_models
from padpp.readers.base import ReadError
from padpp.readers.ocr_rapidocr import Engine
from tests.ocr_models import MODELS, skip_without_ocr_models
from tests.plugin import REPO

BLANK = np.full((200, 600), 255, np.uint8)


def copy_models(tmp_path):
    skip_without_ocr_models()
    for name in ocr_models.OCR_MODELS:
        shutil.copy(MODELS / name, tmp_path / name)
    return tmp_path


def code_of(folder) -> str:
    with pytest.raises(ReadError) as error:
        Engine(folder).read_words(BLANK, "en")
    return error.value.code


def test_without_the_model_files_the_engine_says_so_and_fetches_nothing(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the engine went to the network")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    assert code_of(tmp_path) == "ocr_unavailable"


def test_a_model_file_that_is_not_the_pinned_one_is_refused(tmp_path):
    folder = copy_models(tmp_path)
    assert Engine(folder).read_words(BLANK, "en").words == []  # the copies are good
    name = next(iter(ocr_models.OCR_MODELS))
    (folder / name).write_bytes((folder / name).read_bytes()[:-1] + b"?")
    assert code_of(folder) == "ocr_unavailable"


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_setup_refuses_a_download_that_is_not_the_pinned_file(tmp_path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Reply(b"not a model"))
    with pytest.raises(RuntimeError):
        setup_models.fetch_ocr_models(tmp_path)
    assert list(tmp_path.iterdir()) == []  # nothing half-written is left


def test_setup_does_not_fetch_a_file_that_is_already_there_and_right(tmp_path, monkeypatch):
    folder = copy_models(tmp_path)

    def refuse(*args, **kwargs):
        raise AssertionError("fetched a file that was already there")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    setup_models.fetch_ocr_models(folder)


def test_the_reader_does_not_load_the_downloader():
    """The one module outside the gateway that may use the network is setup_models.py. The
    reader of pictures only needs the list of pinned files, so it must not pull that module in."""
    import subprocess
    import sys

    run = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import sys; sys.path[:0] = sys.argv[1:]; import padpp.readers.document; "
                "print('padpp.setup_models' in sys.modules)"
            ),
            *sys.path,
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    assert run.stdout.decode().strip() == "False"


def test_the_service_declares_every_package_the_ocr_engine_needs_to_start():
    """RapidOCR imports OpenCV (`cv2`) but does not list it as a dependency. It was there only
    because the benchmarks group (docTR) brought it, so a plain `uv sync` gave a service that could
    not read a scan. The package must be named in the service's own dependencies."""
    import tomllib

    names = {
        line.split(">")[0].split("=")[0].split("[")[0].strip().lower()
        for line in tomllib.loads((REPO / "pyproject.toml").read_text("utf-8"))["project"][
            "dependencies"
        ]
    }
    assert {"rapidocr", "onnxruntime", "opencv-python-headless", "numpy", "pillow"} <= names
