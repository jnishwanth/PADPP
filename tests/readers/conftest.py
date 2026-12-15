from dataclasses import replace
from pathlib import Path

import pytest

from padpp.readers.base import ReadError
from tests.ocr_models import MODELS

CONFIG = Path(__file__).parents[2] / "config" / "tools.yaml"


class SkipsWithoutModels:
    """The configured OCR engine, except that a test which reaches for models that are not in the
    models folder is skipped with a reason, not failed. `pytest.skip` is not an Exception, so the
    retry loop does not catch it."""

    def __init__(self, engine):
        self.engine, self.name, self.languages = engine, engine.name, engine.languages

    def read_words(self, image, language):
        try:
            return self.engine.read_words(image, language)
        except ReadError as error:
            if error.code == "ocr_unavailable":
                pytest.skip(f"the OCR models are not in {MODELS}. Run `uv run padpp` once.")
            raise


@pytest.fixture(scope="session")
def tools():
    from padpp.readers.document import load_tools

    real = load_tools(CONFIG, models_folder=MODELS)
    return replace(real, ocr_engine=SkipsWithoutModels(real.ocr_engine))
