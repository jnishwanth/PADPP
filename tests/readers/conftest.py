import os
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
CONFIG = REPO / "config" / "tools.yaml"
MODELS = Path(os.environ.get("PADPP_MODELS_FOLDER", REPO / "models"))


@pytest.fixture(scope="session")
def tools():
    from padpp.readers.document import load_tools

    return load_tools(CONFIG, models_folder=MODELS)
