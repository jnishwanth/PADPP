"""Remove one check at a time from the reading of scans, and say which tests then fail.

DESIGN.md section 8: checks overlap on purpose, so each one needs its own test that fails when only
that check is removed. `prove_fix.py` cannot show that for code that was new in a commit (the commit
cannot be undone alone), so this does it by hand-made edits: for each check below, in a separate
copy of the repo at HEAD, one piece of code is replaced and the named tests are run. A check is
covered if at least one of them fails. Exit code 0 if every check is covered, 1 if not.

    PADPP_MODELS_FOLDER=/abs/path/to/models uv run python scripts/check_removed_checks.py [name...]

Each name is a few words of a check's description to run only that one.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

READERS = "src/padpp/readers/"
PAGES = READERS + "page_images.py"
LIMITS = "tests/readers/test_scan_limits.py"
SCANS = "tests/readers/test_scans.py"
UPRIGHT = "tests/readers/test_upright.py"
MODELS = "tests/readers/test_ocr_models.py"

# (what is removed, file, the code as it is, what it is replaced with, the tests to run)
CHECKS = [
    (
        "picture: size from the header against the pixel limit",
        PAGES,
        'if width * height > limits.max_page_pixels:\n        raise ReadError("too_large")\n    picture.seek(0)',
        "picture.seek(0)",
        [LIMITS + "::test_a_picture_that_claims_a_huge_size_is_refused_before_it_is_opened"],
    ),
    (
        "parent: re-check of the size a child says a page is",
        PAGES,
        "if width < 1 or height < 1 or width * height > limits.max_page_pixels:",
        "if width < 1 or height < 1:",
        [LIMITS + "::test_the_parent_checks_the_size_a_child_says_a_page_is"],
    ),
    (
        "pdf page: size checked before it is drawn",
        PAGES,
        'if round(width * scale + 1) * round(height * scale + 1) > limits.max_page_pixels:\n            raise ReadError("too_large")',
        "pass",
        [LIMITS + "::test_a_page_over_the_pixel_limit_is_refused_before_it_is_drawn"],
    ),
    (
        "pdf: page count checked before any page is drawn",
        PAGES,
        'if len(pdf) > limits.max_pages:\n        raise ReadError("too_many_pages")',
        "pass",
        [LIMITS + "::test_a_pdf_of_too_many_pages_is_refused_before_any_is_drawn"],
    ),
    (
        "parent: byte budget for the pages held at once",
        PAGES,
        "if held > limits.max_drawn_bytes:",
        "if False:",
        [LIMITS + "::test_the_pages_held_at_once_have_a_total_budget"],
    ),
    (
        "parent: a child that sent fewer pages than asked for",
        PAGES,
        "if expected is not None and len(pages) != expected:",
        "if False:",
        [LIMITS + "::test_a_child_that_sends_fewer_pages_than_were_asked_for_is_a_damaged_file"],
    ),
    (
        "child: time limit on drawing",
        READERS + "sandbox.py",
        "time.monotonic() > self.deadline",
        "False",
        [LIMITS + "::test_drawing_pages_stops_at_the_time_limit"],
    ),
    (
        "child: memory ceiling on drawing",
        READERS + "sandbox.py",
        "(used or 0) > self.limits.max_memory_bytes",
        "False",
        [LIMITS + "::test_drawing_pages_stops_at_the_memory_ceiling"],
    ),
    (
        "picture: 16-bit grey scaled to 8 bits",
        PAGES,
        'if picture.mode.startswith("I;16"):',
        "if False:",
        [SCANS + "::test_a_16_bit_picture_reaches_the_reader_with_its_dark_and_light_kept"],
    ),
    (
        "ocr: three tries",
        READERS + "ocr.py",
        "TRIES = 3",
        "TRIES = 1",
        [SCANS + "::test_ocr_failure_is_retried"],
    ),
    (
        "ocr: a wait between tries",
        READERS + "ocr.py",
        "self.sleep(FIRST_WAIT_SECONDS * 2**attempt)",
        "pass",
        [SCANS + "::test_ocr_failure_is_retried"],
    ),
    (
        "ocr: the error is not chained to the library's",
        READERS + "ocr.py",
        'raise ReadError("ocr_failed") from None',
        'raise ReadError("ocr_failed")',
        [SCANS + "::test_ocr_that_keeps_failing_is_given_up_with_a_code_and_nothing_else"],
    ),
    (
        "ocr: a coded refusal is not retried",
        READERS + "ocr.py",
        "except ReadError:\n                raise",
        "except ReadError:\n                pass",
        [SCANS + "::test_a_language_the_engine_lacks_is_refused_and_not_retried"],
    ),
    (
        "engine: language check",
        READERS + "ocr_rapidocr.py",
        "if language not in self.languages:",
        "if False:",
        [SCANS + "::test_unsupported_language_is_refused"],
    ),
    (
        "engine: model fingerprint",
        READERS + "ocr_rapidocr.py",
        "or sha256_of(path) != OCR_MODELS[path.name][1]",
        "",
        [MODELS + "::test_a_model_file_that_is_not_the_pinned_one_is_refused"],
    ),
    (
        "engine: model file must exist",
        READERS + "ocr_rapidocr.py",
        "if not path.is_file()",
        "if False",
        [MODELS + "::test_without_the_model_files_the_engine_says_so_and_fetches_nothing"],
    ),
    (
        "engine: library loggers silenced",
        READERS + "ocr_rapidocr.py",
        "silence_ocr_loggers()\n",
        "pass\n",
        [SCANS + "::test_what_an_ocr_library_logs_is_never_shown"],
    ),
    (
        "setup: fingerprint of a download",
        "src/padpp/setup_models.py",
        "or hashlib.sha256(data).hexdigest() != wanted",
        "",
        [MODELS + "::test_setup_refuses_a_download_that_is_not_the_pinned_file"],
    ),
    (
        "straighten: the scan is straightened before it is read",
        READERS + "image_prep.py",
        "    if clean_up:\n        image = straighten(image)",
        "    if False:\n        image = straighten(image)",
        ["tests/acceptance/test_edge_cases.py::test_a_turned_or_tilted_scan_is_still_read"],
    ),
    (
        "straighten: the best lean is used",
        READERS + "image_prep.py",
        "return float(angles[best])",
        "return 0.0",
        ["tests/readers/test_straighten.py"],
    ),
    (
        "turn: other turns tried when unsure or sideways",
        READERS + "image_prep.py",
        "if _average(best[1]) >= SURE_ENOUGH and not _sideways(best[1]):",
        "if True:",
        [UPRIGHT],
    ),
    (
        "memory: a page larger than A4 at 300 dpi is shrunk before it is read",
        READERS + "ocr.py",
        "read_upright(shrink(image), Retrying",
        "read_upright(image, Retrying",
        [SCANS + "::test_a_page_is_shrunk_to_at_most_a4_at_300_dpi_before_the_engine_sees_it"],
    ),
    (
        "memory: the detector is shown at most 2,000 dots",
        READERS + "ocr_rapidocr.py",
        "MAX_SIDE = 2000",
        "MAX_SIDE = 4000",
        ["tests/readers/test_ocr_memory.py"],
    ),
    (
        "memory: one line is recognised at a time",
        READERS + "ocr_rapidocr.py",
        "REC_BATCH = 1",
        "REC_BATCH = 6",
        ["tests/readers/test_ocr_memory.py"],
    ),
    (
        "tests: an upload that needs OCR skips when the models are missing",
        "tests/acceptance/conftest.py",
        "        if needs_ocr(data):\n            skip_without_ocr_models()",
        "        pass",
        ["tests/test_skips_without_ocr_models.py"],
    ),
    (
        "tests: reading a scan in the reader tests skips when the models are missing",
        "tests/readers/conftest.py",
        'if error.code == "ocr_unavailable":',
        "if False:",
        ["tests/test_skips_without_ocr_models.py"],
    ),
    (
        "tests: copying models skips when the folder lacks them",
        "tests/readers/test_ocr_models.py",
        "def copy_models(tmp_path):\n    skip_without_ocr_models()\n",
        "def copy_models(tmp_path):\n",
        ["tests/test_skips_without_ocr_models.py"],
    ),
    (
        "pipeline: an unread scanned page is flagged",
        "src/padpp/pipeline.py",
        'not_read = [Issue("page_not_read", ())] if unread else []',
        "not_read = []",
        ["tests/test_pipeline.py::test_a_page_that_gave_no_text_is_flagged_not_silently_empty"],
    ),
]


def run(copy: Path, tests: list[str]) -> list[str]:
    env = {
        **os.environ,
        "PYTHONPATH": str(copy / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "-rf"]
    done = subprocess.run(
        command + tests, check=False, cwd=copy, env=env, capture_output=True, text=True
    )
    return re.findall(r"^FAILED (\S+)", done.stdout, re.MULTILINE)


def main(names: list[str]) -> int:
    top = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    scratch = Path(tempfile.mkdtemp(prefix="check_removed_"))
    copy = scratch / "copy"
    subprocess.run(["git", "worktree", "add", "--detach", str(copy), "HEAD"], cwd=top, check=True)
    uncovered = []
    try:
        for what, path, old, new, tests in CHECKS:
            if names and not any(name in what for name in names):
                continue
            target = copy / path
            original = target.read_text("utf-8")
            if original.count(old) != 1:
                print(f"?? {what}: the code to remove was not found exactly once in {path}")
                uncovered.append(what)
                continue
            if run(copy, tests):
                print(f"?? {what}: the tests already fail before the check is removed")
                uncovered.append(what)
                continue
            target.write_text(original.replace(old, new), "utf-8")
            try:
                failed = run(copy, tests)
            finally:
                target.write_text(original, "utf-8")
            if failed:
                print(
                    f"ok  {what}\n      fails: {', '.join(failed[:3])}"
                    + (" ..." if len(failed) > 3 else "")
                )
            else:
                print(f"NOT COVERED  {what}: {', '.join(tests)} still pass")
                uncovered.append(what)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(copy)], cwd=top, check=False)
        shutil.rmtree(scratch, ignore_errors=True)
    print(f"\n{len(uncovered)} not covered" if uncovered else "\nevery check is covered")
    return 1 if uncovered else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
