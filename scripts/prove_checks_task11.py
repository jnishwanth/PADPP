"""Show that each privacy check of Task 11 (cleaning and sensitivity) has a test that fails when
only that check is gone.

    uv run python scripts/prove_checks_task11.py                 # all of them
    uv run python scripts/prove_checks_task11.py --only vault    # those whose name has "vault"

The same method as `prove_checks.py` (it uses that file's `run`): in a separate copy of the repo
at HEAD, change one piece of the code (`old` becomes `new`), run the check's tests, expect them
to fail. Commit first: the copy is made from HEAD. Exit code 0 = every check proved.
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from prove_checks import Check, run

P = "src/padpp/privacy"
TC, TP = "tests/privacy/test_cleaner.py", "tests/test_pipeline.py"
TF, TV = "tests/privacy/test_fields.py", "tests/privacy/test_vault.py"
TS, TW = "tests/privacy/test_sensitivity.py", "tests/test_worker.py"


CHECKS = [
    Check(
        "search neutralises before the finder looks",
        f"{P}/searched.py",
        "    text = neutralise(text)\n    # Passed only when set",
        "    # Passed only when set",
        (
            f"{TC}::test_search_neutralises_before_the_finder_looks",
            f"{TP}::test_the_finder_is_given_text_with_no_angle_brackets",
        ),
    ),
    Check(
        "clean neutralises by itself",
        f"{P}/cleaner.py",
        "    text = neutralise(text)\n    found = _in_order",
        "    found = _in_order",
        (
            f"{TC}::test_clean_neutralises_by_itself",
            f"{TP}::test_a_token_a_bill_prints_is_not_a_token_of_the_clean_text",
        ),
    ),
    Check(
        "the rules' personal values reach the finder as known",
        "src/padpp/pipeline.py",
        "language, known_of(checked), allowed, offices)",
        "language, [], allowed, offices)",
        (
            f"{TP}::test_the_rules_values_are_given_to_the_finder_as_known",
            f"{TP}::test_the_clean_text_hides_what_the_rules_read_wherever_it_is_printed",
        ),
    ),
    Check(
        "the digits of plain dates and amounts reach the finder as allowed",
        "src/padpp/pipeline.py",
        "language, known_of(checked), allowed, offices)",
        "language, known_of(checked), frozenset(), offices)",
        (f"{TP}::test_dates_and_amounts_the_rules_read_are_not_hidden_as_unknown_numbers",),
    ),
    Check(
        "a personal amount or date is never allowed past the safety net (C1)",
        f"{P}/fields.py",
        "        if field.kind is not None:\n            continue\n",
        "",
        (
            f"{TF}::test_a_personal_amount_printed_another_way_is_still_hidden",
            f"{TF}::test_a_personal_date_is_not_allowed_either",
        ),
    ),
    Check(
        "search takes readiness from the finder",
        f"{P}/searched.py",
        "finder.ready, _mint=_MINT",
        "True, _mint=_MINT",
        (
            f"{TC}::test_search_takes_readiness_from_the_finder",
            f"{TP}::test_without_the_models_no_clean_text_is_made_and_the_result_says_so",
        ),
    ),
    Check(
        "clean refuses when detection is not ready",
        f"{P}/cleaner.py",
        "    if not searched.ready:\n        raise DetectionUnavailable\n    text = neutralise(text)",
        "    text = neutralise(text)",
        (f"{TC}::test_clean_refuses_when_detection_is_not_ready",),
    ),
    Check(
        "confirm_public refuses when detection is not ready",
        f"{P}/cleaner.py",
        "    if not searched.ready:\n        raise DetectionUnavailable\n    if searched.findings:",
        "    if searched.findings:",
        (f"{TC}::test_confirm_public_refuses_when_detection_is_not_ready",),
    ),
    Check(
        "findings for another text are refused",
        f"{P}/searched.py",
        "    if searched._digest != digest(neutralise(text)):",
        "    if False:",
        (
            f"{TC}::test_findings_for_another_text_are_refused",
            f"{TC}::test_findings_for_a_changed_text_are_refused",
        ),
    ),
    Check(
        "a Searched not made by search is refused",
        f"{P}/searched.py",
        "    if type(searched) is not Searched or searched not in _MADE:",
        "    if type(searched) is not Searched:",
        (f"{TC}::test_a_hand_made_searched_is_refused",),
    ),
    Check(
        "a Searched needs the key",
        f"{P}/searched.py",
        '        if _mint is not _MINT:\n            raise TypeError("only a search makes a Searched")\n',
        "",
        (f"{TC}::test_findings_cannot_be_made_by_hand",),
    ),
    Check(
        "a CleanText needs the key",
        f"{P}/clean_text.py",
        '        if _mint is not _MINT:\n            raise TypeError("only the cleaning code makes a CleanText")\n',
        "",
        (f"{TC}::test_nobody_can_make_one_with_a_made_up_key",),
    ),
    Check(
        "a CleanText is recorded when made",
        f"{P}/clean_text.py",
        "        _MADE.add(self)\n",
        "        pass\n",
        (f"{TC}::test_a_public_notice_and_a_cleaned_text_are_genuine",),
    ),
    Check(
        "is_genuine looks the CleanText up",
        f"{P}/clean_text.py",
        "    return type(thing) is CleanText and thing in _MADE",
        "    return type(thing) is CleanText",
        (f"{TC}::test_a_forged_clean_text_is_not_genuine",),
    ),
    # Not just "delete the method": __getstate__ below also refuses, so pickle would still be
    # refused. The two overlap on purpose, and this one is shown by what replaces it.
    Check(
        "a CleanText refuses to be pickled or copied",
        f"{P}/clean_text.py",
        '    def __reduce_ex__(self, protocol):\n        # Pickle and copy both come here. A copy of the originals in a file or a message is a leak.\n        raise TypeError("a CleanText cannot be saved or copied")',
        "    def __reduce_ex__(self, protocol):\n        return (str, ('x',))",
        (f"{TC}::test_a_clean_text_cannot_be_pickled_or_copied",),
    ),
    Check(
        "a CleanText refuses __getstate__",
        f"{P}/clean_text.py",
        '        # A serialiser that skips `__reduce_ex__` would ask for this, and the state holds the originals.\n        raise TypeError("a CleanText cannot be saved or copied")',
        "        return None",
        (f"{TC}::test_getstate_refuses_too",),
    ),
    Check(
        "a CleanText repr shows counts only",
        f"{P}/clean_text.py",
        'return f"CleanText({len(self._text)} characters, {len(self._tokens)} tokens)"',
        'return f"CleanText({self._text!r}, {dict(self._originals)!r})"',
        (f"{TC}::test_repr_hides_originals",),
    ),
    Check(
        "a CleanText cannot be subclassed",
        f"{P}/clean_text.py",
        '        raise TypeError("a CleanText cannot be subclassed")',
        "        pass",
        (f"{TC}::test_a_clean_text_cannot_be_subclassed",),
    ),
    Check(
        "every spelling is kept",
        f"{P}/cleaner.py",
        "        if value not in spellings.setdefault(token, []):\n            spellings[token].append(value)",
        "        spellings.setdefault(token, [value])",
        (f"{TC}::test_every_spelling_hidden_under_a_token_is_kept",),
    ),
    Check(
        "the book is asked once",
        f"{P}/cleaner.py",
        "    originals = book.originals()\n",
        "    originals = {token: book.originals()[token] for token in book.originals()}\n",
        (f"{TC}::test_cleaning_a_thousand_findings_asks_the_book_once",),
    ),
    Check(
        "the level follows what the finder found",
        "src/padpp/pipeline.py",
        "kinds = {f.kind for f in found} | kinds_of(checked)",
        "kinds = kinds_of(checked)",
        (f"{TP}::test_a_bill_holding_a_pan_is_restricted",),
    ),
    Check(
        "a type added later gives its own floor",
        f"{P}/sensitivity.py",
        "FLOOR.get(doc_type, floor)",
        "FLOOR.get(doc_type, Sensitivity.RESTRICTED)",
        (
            f"{TS}::test_a_type_added_later_starts_where_it_says_and_rises_when_it_holds_personal_data",
        ),
    ),
    Check(
        "the trace counts what was hidden, by kind",
        "src/padpp/pipeline.py",
        'record["hidden"] = dict(Counter(str(f.kind) for f in found))',
        'record["hidden"] = {}',
        (f"{TP}::test_the_trace_counts_what_was_hidden_by_kind_and_never_shows_it",),
    ),
    Check(
        "the vault masks an Aadhaar inside a value of another kind",
        f"{P}/vault.py",
        "                if kind not in _MAY_HOLD_TWELVE:",
        "                if False:",
        (f"{TV}::test_an_aadhaar_inside_a_value_of_another_kind_is_masked",),
    ),
    Check(
        "the vault gives a twelve-digit consumer number back whole",
        f"{P}/vault.py",
        "_MAY_HOLD_TWELVE = {Kind.CONSUMER_NO}",
        "_MAY_HOLD_TWELVE = set()",
        (f"{TV}::test_a_twelve_digit_consumer_number_is_kept_whole",),
    ),
    Check(
        "the worker loads the models before its first job",
        "src/padpp/worker.py",
        "        self._load_the_finder()\n        due = None",
        "        due = None",
        (f"{TW}::test_the_models_load_when_the_worker_starts_not_inside_the_first_job",),
    ),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="run the checks whose name contains this")
    args = parser.parse_args(argv)
    top = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
    )
    chosen = [c for c in CHECKS if not args.only or args.only.lower() in c.name.lower()]
    results = run(top, chosen)
    for check, outcome in results:
        print(f"{outcome:11} {check.name}")
        if outcome != "PROVED":
            print(f"            {check.tests[0]}")
    return 0 if all(outcome == "PROVED" for _, outcome in results) else 1


if __name__ == "__main__":
    sys.exit(main())
