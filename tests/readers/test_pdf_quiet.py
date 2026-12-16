"""A library's message about the document is never printed."""

import os
import subprocess
import sys

import pytest

from tests.ocr_models import MODELS, needs_ocr, skip_without_ocr_models
from tests.readers import crafted
from tests.readers.conftest import CONFIG
from tests.readers.test_document import pdf_with_pages

DATA = pdf_with_pages(1)

# ---- 2. Nothing a library says about the document may be printed ----

_QUIET = """
import sys
from pathlib import Path
from padpp.readers.document import load_tools, read_document
from tests.readers import crafted

def main():
    tools = load_tools(Path(sys.argv[2]), models_folder=Path(sys.argv[3]))
    data = crafted.warning_pdf()
    if sys.argv[1] == "direct":
        tools.pdf_reader.read_words(data)
    else:
        read_document(data, tools)
    print("done")

if __name__ == "__main__":
    main()
"""


@pytest.mark.parametrize("path", ["direct", "full"])
def test_a_library_warning_that_quotes_the_document_is_never_printed(path):
    if path == "full" and needs_ocr(crafted.warning_pdf()):
        skip_without_ocr_models()  # the page has no text of its own, so reading it takes OCR
    run = subprocess.run(
        [sys.executable, "-c", _QUIET, path, str(CONFIG), str(MODELS)],
        capture_output=True,
        check=True,
        timeout=30,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    assert run.stdout.decode().strip() == "done"
    assert run.stderr == b""


_CHATTY = """
from padpp.readers.limits import Limits
from padpp.readers.sandbox import read_pdf_words
from tests.readers import fakes
from tests.readers.test_document import pdf_with_pages

def main():
    read_pdf_words(fakes.Chatty(), pdf_with_pages(1), Limits())

if __name__ == "__main__":
    main()
"""


def test_the_child_prints_nothing_even_to_the_standard_streams():
    # A reader that prints, as a library might, from inside the child.
    run = subprocess.run(
        [sys.executable, "-c", _CHATTY],
        capture_output=True,
        check=False,
        timeout=30,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    assert (run.stdout, run.stderr) == (b"", b"")
