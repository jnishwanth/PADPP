"""A fresh checkout has no OCR models (git ignores the models folder). A test that reads a scan
is then skipped, with the reason, and not failed. This runs real pytest on a few such tests with
an empty models folder."""

import os
import re
import subprocess
import sys

import pytest

from tests.plugin import FAST, REPO

CASES = [
    "tests/readers/test_scans.py::test_turned_pages_are_read",
    "tests/readers/test_ocr_models.py::test_a_model_file_that_is_not_the_pinned_one_is_refused",
    "tests/acceptance/test_reading.py::test_scanned_bills_get_at_least_nine_fields_in_ten_right",
    "tests/acceptance/test_uploading.py::test_every_kind_of_file_is_accepted_and_finishes",
    "tests/acceptance/test_operations.py::test_a_failing_ocr_engine_is_tried_again_with_longer_waits",
    "tests/readers/test_pdf_quiet.py::test_a_library_warning_that_quotes_the_document_is_never_printed[full]",
]


@pytest.mark.parametrize("case", CASES)
def test_a_test_that_needs_the_ocr_models_is_skipped_when_they_are_missing(case, tmp_path):
    # Without the --fast flag of an outer run: this is about models that are really missing.
    env = {k: v for k, v in os.environ.items() if k != FAST}
    env["PADPP_MODELS_FOLDER"] = str(tmp_path / "no-models")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", case, "-q", "-rs", "-p", "no:cacheprovider"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert not re.search(r"\d+ (failed|error)", run.stdout), run.stdout[-800:]
    assert "skipped" in run.stdout and "OCR models are not in" in run.stdout, run.stdout[-800:]


DETECTOR_CASES = [
    "tests/acceptance/test_gateway.py::test_no_personal_value_reaches_any_llm",
    "tests/acceptance/test_results.py",
    "tests/acceptance/test_operations.py::test_a_new_type_works_with_one_folder_and_two_lines",
]


@pytest.mark.parametrize("case", DETECTOR_CASES)
def test_a_test_that_needs_the_detector_models_is_skipped_with_what_to_do(case, tmp_path):
    # Without the --fast flag of an outer run: this is about models that are really missing.
    env = {k: v for k, v in os.environ.items() if k != FAST}
    env["PADPP_MODELS_FOLDER"] = str(tmp_path / "no-models")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", case, "-q", "-rs", "-p", "no:cacheprovider"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert not re.search(r"\d+ (failed|error)", run.stdout), run.stdout[-800:]
    assert "skipped" in run.stdout and "run `uv run padpp` once" in run.stdout, run.stdout[-800:]
