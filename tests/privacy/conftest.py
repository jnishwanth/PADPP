"""The detector models are big, so they load once for the whole run, and only when they exist."""

import pytest

from tests.acceptance.conftest import MODELS


@pytest.fixture(scope="session")
def models():
    from padpp.setup_models import CHITRAGUPTA_FOLDER, DONE, GLINER_FOLDER

    if not all((MODELS / name / DONE).exists() for name in (GLINER_FOLDER, CHITRAGUPTA_FOLDER)):
        pytest.skip(f"the detector models are not in {MODELS}. Run `uv run padpp` once first.")
    return MODELS


@pytest.fixture(scope="session")
def gliner(models):
    from padpp.privacy.detectors.gliner_names import load_gliner

    return load_gliner(models)


@pytest.fixture(scope="session")
def chitragupta(models):
    from padpp.privacy.detectors.chitragupta_names import load_chitragupta

    return load_chitragupta(models)


@pytest.fixture(scope="session")
def finder(models):
    """The finder the service builds, with the winning detectors loaded."""
    from padpp.privacy.finder import build_finder

    built = build_finder(models)
    assert built.ready
    return built
