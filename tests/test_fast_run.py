"""`uv run pytest --fast` treats the detector models as absent, so the tests that load them skip
with a reason, and the rest of the suite runs in minutes instead of a quarter of an hour."""

import subprocess
import sys

from tests.plugin import REPO


def run(*args: str) -> str:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout + done.stderr


def test_a_fast_run_skips_a_test_that_loads_a_detector_model_and_says_why():
    said = run(
        "--fast",
        "tests/privacy/test_detectors.py::test_each_model_loads_with_no_network_and_an_empty_cache",
    )
    assert "skipped" in said and "--fast" in said, said


def test_a_fast_run_skips_a_test_that_starts_the_service_with_the_models():
    said = run("--fast", "tests/test_service_stop.py")
    assert "2 skipped" in said and "--fast" in said, said


def test_a_fast_run_still_runs_the_proof_without_the_models():
    said = run(
        "--fast",
        "tests/integration/test_no_pii_reaches_llm.py",
        "-k",
        "without_the_models and bill_bescom",
    )
    assert "1 passed" in said, said
