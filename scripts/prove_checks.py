"""Show that each privacy check of the finder has a test that fails when only that check is gone.

    uv run python scripts/prove_checks.py            # all of them
    uv run python scripts/prove_checks.py --only safety   # those whose name has "safety"

`prove_fix.py` undoes a whole commit. Several checks of the finder were written together, and a
later commit changed the lines of an earlier one, so a commit cannot always be undone alone. This
takes each check out one at a time instead: in a separate copy of the repo at HEAD, it changes one
piece of the code (`OLD` becomes `NEW`), runs the check's tests, and expects them to fail. A copy,
so the working tree is never touched, and a run that is stopped halfway leaves nothing behind.

Set PADPP_MODELS_FOLDER to the models folder, or the checks that need the real models skip, and
are reported "not proved". Exit code 0 = every check proved.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from prove_fix import PYTEST_FAILED, PYTEST_PASSED, _git, _run_tests

DETECTORS = "src/padpp/privacy/detectors"
D, F, L = f"{DETECTORS}/context.py", "src/padpp/privacy/finder.py", "src/padpp/privacy/leftovers.py"
TD, TF = "tests/privacy/test_detectors.py", "tests/privacy/test_finder.py"


@dataclass(frozen=True)
class Check:
    name: str
    path: str
    old: str
    new: str
    tests: tuple[str, ...]


CHECKS = [
    Check(
        "relative-name address",
        D,
        "            found.append(address)\n    return found",
        "            pass\n    return found",
        (f"{TD}::test_an_address_after_a_relative_s_name_is_found_though_nothing_says_residing",),
    ),
    Check(
        "boxed addresses",
        D,
        "            *_boxed_addresses(text, words),\n",
        "",
        (f"{TD}::test_an_address_in_a_box_beside_another_is_found_line_by_line",),
    ),
    Check(
        "cell addresses",
        D,
        "            *_cell_addresses(text),\n",
        "",
        (f"{TD}::test_a_cell_of_a_spreadsheet_row_that_ends_in_a_pin_code_is_an_address",),
    ),
    Check(
        "account, card, birth date labels",
        "config/languages/en.yaml",
        "    - date of birth\n",
        "",
        (f"{TD}::test_context_finds_accounts_cards_birth_dates_and_upi_ids_by_their_label",),
    ),
    Check(
        "UPI handles",
        D,
        "            *_handles(text, words),\n",
        "",
        (f"{TD}::test_context_finds_accounts_cards_birth_dates_and_upi_ids_by_their_label",),
    ),
    Check(
        "survey and plot labels",
        "config/languages/en.yaml",
        "  PLOT_NO:\n    - plot no\n",
        "  PLOT_NO:\n    - xxplotxx\n",
        (f"{TD}::test_context_finds_a_survey_or_plot_number_by_its_label",),
    ),
    Check(
        "short known values with a digit",
        f"{DETECTORS}/known.py",
        "return size >= MIN_VALUE_WITH_DIGIT",
        "return size >= MIN_VALUE",
        (f"{TD}::test_a_short_number_the_rules_read_is_hidden_wherever_it_is_printed",),
    ),
    Check(
        "any script in the context layer",
        D,
        '_VALUE = re.compile(r"[^\\W_][^\\s,;:()]*',
        '_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\\-/]*',
        (f"{TD}::test_context_reads_letters_and_digits_of_any_script",),
    ),
    Check(
        "PIN code of any script",
        D,
        "if unicodedata.digit(match.group()[0]) != 0:",
        "if match.group()[0] in '123456789':",
        (f"{TD}::test_a_cell_ending_in_a_pin_code_of_any_script_is_an_address",),
    ),
    Check(
        "safety net",
        F,
        "for f in find_leftovers(text, covered, allowed)",
        "for f in []",
        (f"{TF}::test_unexplained_long_numbers_and_codes_are_hidden",),
    ),
    Check(
        "safety net: numbers in groups",
        L,
        "\\d{3,5}(?:(?: ?[\\-_] ?| )\\d{3,5})+|",
        "",
        (f"{TF}::test_a_number_printed_in_groups_is_hidden_as_one_number",),
    ),
    Check(
        "known values",
        F,
        "extra = [KnownValues(list(known))] if known else []",
        "extra = []",
        (f"{TF}::test_known_values_are_hidden_with_no_detector_at_all",),
    ),
    Check(
        "a PIN code never gives the kind",
        F,
        "if piece.kind is Kind.PINCODE:",
        "if False:",
        (f"{TF}::test_a_pin_code_inside_an_address_leaves_the_stretch_an_address",),
    ),
    Check(
        "an ID kind is an ID in any layer",
        F,
        "if piece.kind in id_order:",
        "if piece.kind in id_order and piece.rank is Rank.ID:",
        (
            f"{TF}::test_a_model_piece_of_a_sensitive_kind_wins_over_a_longer_less_sensitive_id_piece",
        ),
    ),
    Check(
        "Presidio keeps each detector's results apart",
        f"{DETECTORS}/presidio_engine.py",
        'entity_type=f"{self.name}{SEPARATOR}{item.kind.value}",',
        "entity_type=item.kind.value,",
        (f"{TF}::test_a_higher_scoring_model_aadhaar_does_not_cancel_the_id_layers_piece",),
    ),
    Check(
        "ready can be forced off",
        F,
        "            not self._forced_off\n            and bool(self.required)",
        "            bool(self.required)",
        (f"{TF}::test_ready_can_be_forced_to_false_and_never_to_true",),
    ),
    Check(
        "ready can never be forced on",
        F,
        "if value is not False:",
        "if False:",
        (f"{TF}::test_ready_refuses_anything_but_false",),
    ),
    Check(
        "cutting a piece always makes progress",
        f"{DETECTORS}/gliner_names.py",
        "    cut = min(max(cut, 1), len(piece) - 1)\n    overlap = min(OVERLAP, middle // 4, cut - 1, len(piece) - cut - 1)",
        "    overlap = min(OVERLAP, middle // 4)",
        (f"{TD}::test_a_piece_that_never_fits_ends_and_loses_none_of_its_text",),
    ),
    Check(
        "torch's note is silenced before torch is imported",
        "src/padpp/privacy/__init__.py",
        ".setLevel(logging.CRITICAL)",
        ".setLevel(logging.NOTSET)",
        (f"{TD}::test_importing_any_privacy_module_first_prints_nothing_that_is_not_json",),
    ),
    Check(
        "most sensitive ID kind wins",
        F,
        "return (Rank.ID, id_order[piece.kind], piece.rank,",
        "return (Rank.ID, 0, piece.rank,",
        (f"{TF}::test_an_aadhaar_joined_to_another_id_gives_the_whole_stretch_its_kind",),
    ),
    Check(
        "overlaps are one stretch",
        F,
        "if groups and piece.start <= max(p.end for p in groups[-1]):",
        "if False:",
        (f"{TF}::test_findings_that_overlap_are_hidden_as_one_stretch",),
    ),
    Check(
        "Chitragupta keeps every tag",
        f"{DETECTORS}/chitragupta_names.py",
        'KINDS.get(item["entity_group"], UNLISTED)',
        'KINDS.get(item["entity_group"], Kind.PERSON)',
        (f"{TD}::test_a_tag_nobody_listed_is_still_hidden_as_a_code",),
    ),
    Check(
        "Chitragupta ID tags",
        f"{DETECTORS}/chitragupta_names.py",
        '    "PHONE": Kind.PHONE,\n',
        "",
        (f"{TD}::test_each_chitragupta_tag_is_hidden_as_its_kind",),
    ),
    Check(
        "Chitragupta token limit",
        f"{DETECTORS}/chitragupta_names.py",
        "if limit and tokenizer",
        "if False",
        (f"{TD}::test_chitragupta_is_never_given_a_piece_over_its_token_limit",),
    ),
    Check(
        "GLiNER word limit",
        f"{DETECTORS}/gliner_names.py",
        "            if limit\n            else (lambda piece: True)",
        "            if False\n            else (lambda piece: True)",
        (f"{TD}::test_gliner_is_never_given_more_words_than_its_limit",),
    ),
    Check(
        "GLiNER line breaks as spaces",
        f"{DETECTORS}/gliner_names.py",
        'flat = piece.replace("\\r", " ").replace("\\n", " ")',
        "flat = piece",
        (f"{TD}::test_gliner_gets_the_two_labels_and_the_threshold_and_no_line_breaks",),
    ),
    Check(
        "pieces start 800 apart",
        f"{DETECTORS}/gliner_names.py",
        "STEP = 800",
        "STEP = 1200",
        (f"{TD}::test_a_text_is_cut_in_pieces_of_1200_starting_800_apart",),
    ),
    Check(
        "GLiNER is in the built finder",
        "config/tools.yaml",
        "pii_detectors: [gliner, chitragupta]",
        "pii_detectors: [chitragupta]",
        (
            f"{TF}::test_a_value_only_one_model_finds_is_hidden_by_the_built_finder_and_not_without_it",
            f"{TF}::test_the_models_the_service_uses_are_the_ones_the_config_names",
        ),
    ),
    Check(
        "Chitragupta is in the built finder",
        "config/tools.yaml",
        "pii_detectors: [gliner, chitragupta]",
        "pii_detectors: [gliner]",
        (
            f"{TF}::test_a_value_only_one_model_finds_is_hidden_by_the_built_finder_and_not_without_it",
            f"{TF}::test_the_models_the_service_uses_are_the_ones_the_config_names",
        ),
    ),
    Check(
        "ready needs every model",
        F,
        "            and all(name in held for name in self.required)",
        "            and True",
        (f"{TF}::test_a_finder_is_ready_only_when_every_detector_it_requires_is_in_it",),
    ),
    Check(
        "ready needs a model named",
        F,
        "            and bool(self.required)\n",
        "",
        (f"{TF}::test_a_config_that_names_no_model_is_not_ready",),
    ),
    Check(
        "every model is fetched",
        "src/padpp/setup_models.py",
        "            except ModelsUnavailable:\n                failed.append(name)",
        "            except ModelsUnavailable:\n                raise",
        ("tests/test_setup_models.py::test_the_second_model_is_fetched_even_when_the_first_fails",),
    ),
    Check(
        "offline switch",
        "src/padpp/setup_models.py",
        'os.environ["HF_HUB_OFFLINE"] = "1"',
        "pass",
        (
            "tests/test_setup_models.py::test_a_missing_model_is_fetched_and_the_libraries_go_offline",
        ),
    ),
    Check(
        "no progress bar on fetch",
        "src/padpp/setup_models.py",
        "    disable_progress_bars()\n    try:",
        "    try:",
        ("tests/test_setup_models.py::test_fetching_draws_no_progress_bar",),
    ),
    Check(
        "models fetched at startup",
        "src/padpp/cli.py",
        "ensure_models(settings.models_folder)",
        "pass",
        ("tests/test_cli_main.py::test_the_models_are_fetched_at_startup_from_the_models_folder",),
    ),
]


def run(repo: Path, checks: list[Check]) -> list[tuple[Check, str]]:
    scratch = Path(tempfile.mkdtemp(prefix="prove_checks_"))
    copy = scratch / "copy"
    results = []
    try:
        if _git(repo, "worktree", "add", "--detach", str(copy), "HEAD").returncode != 0:
            raise SystemExit("Can't tell: could not make a separate copy of the repo.")
        # The copy has no models folder of its own: point it at the one in use.
        for check in checks:
            path = copy / check.path
            original = path.read_text("utf-8")
            if original.count(check.old) != 1:
                results.append((check, "CAN'T TELL (the piece to change is not there once)"))
                continue
            baseline = _run_tests(copy, list(check.tests))
            if baseline != PYTEST_PASSED:
                results.append((check, "CAN'T TELL (the tests fail before anything is changed)"))
                continue
            path.write_text(original.replace(check.old, check.new, 1), "utf-8")
            try:
                code = _run_tests(copy, list(check.tests))
            finally:
                path.write_text(original, "utf-8")
            results.append((check, "PROVED" if code == PYTEST_FAILED else "NOT PROVED"))
    finally:
        _git(repo, "worktree", "remove", "--force", str(copy))
        _git(repo, "worktree", "prune")
        shutil.rmtree(scratch, ignore_errors=True)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="run the checks whose name contains this")
    args = parser.parse_args(argv)
    top = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    checks = [c for c in CHECKS if not args.only or args.only.lower() in c.name.lower()]
    results = run(top, checks)
    for check, outcome in results:
        print(f"{outcome:11} {check.name}")
    return 0 if all(outcome == "PROVED" for _, outcome in results) else 1


if __name__ == "__main__":
    sys.exit(main())
