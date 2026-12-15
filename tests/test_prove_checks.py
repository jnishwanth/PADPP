"""The tables of checks in scripts/prove_checks.py, prove_checks_task11.py and
prove_checks_task12.py must keep matching the code they change. (The "task11" and "task12" in the
file names are from the plan the service was built by: privacy cleaning, and the LLM gateway.)"""

from pathlib import Path

import pytest
from prove_checks import CHECKS
from prove_checks_task11 import CHECKS as PRIVACY_CHECKS
from prove_checks_task12 import CHECKS as GATEWAY_CHECKS

REPO = Path(__file__).resolve().parents[1]
ALL = [*CHECKS, *PRIVACY_CHECKS, *GATEWAY_CHECKS]


@pytest.mark.parametrize("check", ALL, ids=lambda c: c.name)
def test_the_piece_each_check_changes_is_in_the_code_exactly_once(check):
    assert (REPO / check.path).read_text("utf-8").count(check.old) == 1
    assert check.old != check.new


def test_every_test_a_check_names_exists():
    for check in ALL:
        for test in check.tests:
            path, _, name = test.partition("::")
            assert f"def {name}" in (REPO / path).read_text("utf-8"), test


def test_no_two_checks_have_the_same_name():
    names = [check.name for check in ALL]
    assert len(names) == len(set(names))
