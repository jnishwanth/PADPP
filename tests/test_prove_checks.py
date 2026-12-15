"""The table of checks in scripts/prove_checks.py must keep matching the code it changes."""

from pathlib import Path

import pytest
from prove_checks import CHECKS

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.name)
def test_the_piece_each_check_changes_is_in_the_code_exactly_once(check):
    assert (REPO / check.path).read_text("utf-8").count(check.old) == 1
    assert check.old != check.new


def test_every_test_a_check_names_exists():
    for check in CHECKS:
        for test in check.tests:
            path, _, name = test.partition("::")
            assert f"def {name}" in (REPO / path).read_text("utf-8"), test
