"""Checks on the requirement list itself, and on the report that says what is done.

If these were wrong, the report could say "met" about something nobody tested. So they are
tested before anything else.
"""

import re
import subprocess
import sys

import pytest

from synthetic.common import Truth
from tests.helpers import assert_no_pii
from tests.plugin import REPO, read_requirements, status_of, tagged_tests

ROWS = read_requirements(REPO / "docs/requirements.md")
NEEDS_A_TEST = {r.id for r in ROWS if r.task.isdigit() and not r.id.startswith("DOC-")}


@pytest.fixture(scope="module")
def tagged():
    """Every test in tests/acceptance, with its requirement IDs and the task it waits for."""
    return tagged_tests(REPO / "tests/acceptance")


def truth_with(pii: list[tuple[str, str]]) -> Truth:
    return Truth(doc_type="", fields={}, pii=pii, lookalikes=[])


# ---- The list ----


def test_the_list_is_read_whole():
    assert len(ROWS) == len({r.id for r in ROWS}) == 61
    assert {r.id for r in ROWS if not r.task.isdigit()} == {"PII-6"}  # a bonus, with no test yet
    leak = next(r for r in ROWS if r.id == "LEAK-1")  # its row is in bold
    assert (leak.requirement, leak.task) == ("No sensitive value reaches an LLM", "18")


def test_every_requirement_has_a_test(tagged):
    assert {i for t in tagged for i in t.requirement_ids} == NEEDS_A_TEST


def test_every_requirement_test_says_what_it_proves(tagged):
    assert [t.nodeid for t in tagged if not t.requirement_ids] == []


def test_no_test_is_left_pending_past_its_task(tagged):
    """The list names the last task a requirement needs, so a mark may be earlier, never later."""
    last_task = {r.id: int(r.task) for r in ROWS if r.task.isdigit()}
    late = [t for t in tagged if t.task and any(t.task > last_task[i] for i in t.requirement_ids)]
    assert late == []


# ---- The leak check ----


def test_the_leak_check_catches_leaks():
    truth = truth_with(pii=[("PERSON", "Murugan Selvaraj"), ("AADHAAR", "4821 7736 1094")])
    for leak in ("MURUGAN", "selvaraj m", "482177361094", "4821-7736-1094"):
        with pytest.raises(AssertionError):
            assert_no_pii(f"x {leak} y", truth)
    assert_no_pii("<PERSON_1> paid 1,905.60", truth)
    assert_no_pii("Using his own funds", truth_with(pii=[("PERSON", "Gurmukh Singh Dhaliwal")]))


# ---- The report ----

BILL = next(r for r in ROWS if r.id == "BILL-1")


@pytest.mark.parametrize(
    "outcomes,want",
    [
        (["passed", "passed"], "met"),
        (["passed", "pending Task 9"], "pending Task 9"),
        (["pending Task 9", "pending Task 14", "passed"], "pending Task 14"),
        (["passed", "skipped"], "NOT CHECKED"),
        (["skipped", "pending Task 9"], "NOT CHECKED"),
        (["passed", "not run"], "NOT CHECKED"),
        (["passed", "failed", "pending Task 9", "skipped"], "FAILING"),
        ([], "NO TEST"),
    ],
)
def test_only_passing_tests_make_a_requirement_met(outcomes, want):
    assert status_of(BILL, outcomes) == want


def test_a_requirement_proved_by_a_document_is_never_called_met():
    row = next(r for r in ROWS if r.id == "DOC-2")
    assert status_of(row, []).startswith("by document DESIGN.md")


TOY_LIST = """
| ID | Requirement | What the test checks | Task |
|---|---|---|---|
| **AAA-1** | **All pass** | x | 1 |
| BBB-1 | One is skipped | x | 1 |
| CCC-1 | One is pending | x | 2 |
| DDD-1 | One is in a file that was not run | x | 1 |
| EEE-1 | Set-up breaks | x | 1 |
| FFF-1 | Passes with the mark still on | x | 2 |
| GGG-1 | Skips itself half way | x | 1 |
| HHH-1 | Clean-up breaks | x | 1 |
| III-1 | Marked pending with another reason | x | 1 |
"""
TOY_TESTS = """
import pytest
from tests.plugin import pending, req

@pytest.fixture
def broken(): raise RuntimeError
@pytest.fixture
def broken_after():
    yield
    raise RuntimeError

@req("AAA-1")
def test_a(): pass
@req("AAA-1", "BBB-1", "CCC-1", "DDD-1")
def test_b(): pass
@req("BBB-1")
@pytest.mark.skip(reason="no")
def test_c(): pass
@req("CCC-1")
@pytest.mark.parametrize("n", [1, pytest.param(2, marks=pending("Task 2"))])
def test_d(n): assert n == 1
@req("EEE-1")
def test_e(broken): pass
@req("FFF-1")
@pending("Task 2")
def test_f(): pass
@req("GGG-1")
def test_g(): pytest.skip("no")
@req("HHH-1")
def test_h(broken_after): pass
@req("III-1")
@pytest.mark.xfail(reason="later")
def test_i(): pass
"""


def toy_report(tmp_path, *options: str) -> tuple[dict[str, str], str]:
    """A real run on a toy project, told to run only one of its two test files."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/requirements.md").write_text(TOY_LIST)
    folder = tmp_path / "tests/acceptance"
    folder.mkdir(parents=True)
    (folder / "test_one.py").write_text(TOY_TESTS)
    (folder / "test_two.py").write_text(
        "from tests.plugin import req\n@req('DDD-1')\ndef test_x(): assert False\n"
    )
    command = [sys.executable, "-m", "pytest", "-p", "tests.plugin", "--requirements", *options]
    done = subprocess.run(
        [*command, "tests/acceptance/test_one.py"],
        cwd=tmp_path,
        env={"PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    printed = dict(re.findall(r"^([A-Z]{3}-1) +(\S+(?: \S+)*)", done.stdout, re.MULTILINE))
    return printed, done.stdout + done.stderr


def test_the_printed_report(tmp_path):
    printed, said = toy_report(tmp_path)
    assert printed == {
        "AAA-1": "met",
        "BBB-1": "NOT CHECKED",
        "CCC-1": "pending Task 2",
        "DDD-1": "NOT CHECKED",
        "EEE-1": "FAILING",
        "FFF-1": "FAILING",
        "GGG-1": "NOT CHECKED",
        "HHH-1": "FAILING",
        "III-1": "NOT CHECKED",
    }, said


def test_a_test_that_passes_while_marked_pending_is_never_met_even_without_the_mark(tmp_path):
    """`--runxfail` switches the marks off, so a pending test that passes is recorded as passed."""
    printed, said = toy_report(tmp_path, "--runxfail")
    assert printed["AAA-1"] == "met", said
    assert printed["FFF-1"] == "FAILING", said  # passes, but is still marked pending
    assert printed["III-1"] == "FAILING", said  # the same, with a reason that isn't "Task N"
