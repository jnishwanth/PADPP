from pathlib import Path

import pytest

CONFIG = Path(__file__).parents[2] / "config" / "tools.yaml"


@pytest.fixture(scope="session")
def tools():
    from padpp.readers.tools import load_tools

    return load_tools(CONFIG)
