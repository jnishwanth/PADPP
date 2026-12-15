import re
import shutil
from pathlib import Path

import pytest
import yaml

from padpp.models import Page, RawDocument, Word

CONFIG = Path(__file__).parents[2] / "config"


def text_page(text: str, confidence: float = 1.0, is_scan: bool = False) -> Page:
    """A page made from plain text. Its words have no boxes, as in a Word file."""
    words = [
        Word(m[0], m.start(), m.end(), (0, 0, 0, 0), confidence) for m in re.finditer(r"\S+", text)
    ]
    return Page(1, text, words, is_scan)


@pytest.fixture(scope="session")
def read():
    """Read a made-up sample the way the service will, with the reader chosen in config."""
    from padpp.readers.document import load_tools, read_document

    from tests.acceptance.conftest import MODELS

    # Scans need the OCR model files: PADPP_MODELS_FOLDER, as for the acceptance tests.
    tools = load_tools(CONFIG / "tools.yaml", models_folder=MODELS)
    return lambda sample: read_document(sample.data, tools)


@pytest.fixture
def read_pages():
    """Pages of plain text as one document, each page a string."""

    def make(*texts: str) -> RawDocument:
        return RawDocument([Page(n, t, _words(t), False) for n, t in enumerate(texts, 1)])

    return make


def _words(text: str) -> list[Word]:
    return [Word(m[0], m.start(), m.end(), (0, 0, 0, 0), 1.0) for m in re.finditer(r"\S+", text)]


@pytest.fixture
def read_text():
    return lambda text: RawDocument([text_page(text)])


@pytest.fixture
def copy_boards(tmp_path):
    """A copy of config/boards in a temp folder, with more boards added as `{name: contents}`."""

    count = []

    def copy(folder: Path | None = None, extra: dict[str, dict] | None = None) -> Path:
        count.append(1)
        target = (folder or tmp_path) / f"boards{len(count)}"
        shutil.copytree(CONFIG / "boards", target)
        for name, contents in (extra or {}).items():
            (target / f"{name}.yaml").write_text(yaml.safe_dump(contents), encoding="utf-8")
        return target

    return copy
