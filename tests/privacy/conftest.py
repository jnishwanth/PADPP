"""The detector models are big, so they load once for the whole run, and only when they exist."""

import pytest

from tests.acceptance.conftest import MODELS


@pytest.fixture(scope="session")
def models():
    from padpp.setup_models import CHITRAGUPTA_FOLDER, DONE, GLINER_FOLDER
    from tests.ocr_models import fast_run, why_no_detector_models

    if fast_run() or not all(
        (MODELS / name / DONE).exists() for name in (GLINER_FOLDER, CHITRAGUPTA_FOLDER)
    ):
        pytest.skip(why_no_detector_models(MODELS))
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
