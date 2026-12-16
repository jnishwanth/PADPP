"""Ties each requirement test to its line in docs/requirements.md, and reports what is done.

    @req("BILL-1")        this test proves requirement BILL-1

A test marked `xfail` under a requirement is a known limit: the requirement is not called met.

`uv run pytest --requirements` runs the tests, then prints every requirement and its status.
"""

import os
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).parents[1]
LIST = "docs/requirements.md"
FAST = "PADPP_FAST_TESTS"
TESTS = "tests/acceptance"


def req(*requirement_ids: str) -> pytest.MarkDecorator:
    return pytest.mark.req(*requirement_ids)


# ---- Reading the list and the tests ----


@dataclass(frozen=True)
class Requirement:
    id: str
    requirement: str
    proof: str  # what the test checks, or the document that proves it

    @property
    def bonus(self) -> bool:
        """An optional item of the brief, which may have no test."""
        return "(stretch)" in self.requirement or "(bonus)" in self.requirement


def read_requirements(path: Path) -> list[Requirement]:
    rows = []
    for line in path.read_text("utf-8").splitlines():
        cells = [cell.strip().strip("*") for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and re.fullmatch(r"[A-Z]+-\d+", cells[0]):
            rows.append(Requirement(*cells))
    return rows


@dataclass(frozen=True)
class TaggedTest:
    nodeid: str
    requirement_ids: tuple[str, ...]
    marked: bool = False  # carries an xfail mark


def tagged_tests(folder: Path, root: Path = REPO) -> list[TaggedTest]:
    """Every test in a folder. Pytest itself finds them, so none can be missed."""

    class Finder:
        def __init__(self) -> None:
            self.items: list[pytest.Item] = []

        def pytest_collection_finish(self, session: pytest.Session) -> None:
            self.items = session.items

    finder = Finder()
    quiet = ["--collect-only", "-p", "no:terminal", "-p", "no:cacheprovider"]
    code = pytest.main([*quiet, "--rootdir", str(root), str(folder)], plugins=[finder])
    if code != pytest.ExitCode.OK:
        raise RuntimeError(f"The tests in {folder} could not be listed: {code!r}")
    return [_tagged(item) for item in finder.items]


def _tagged(item: pytest.Item) -> TaggedTest:
    ids = dict.fromkeys(i for mark in item.iter_markers("req") for i in mark.args)
    return TaggedTest(item.nodeid, tuple(ids), any(item.iter_markers("xfail")))


# ---- The report ----


def status_of(row: Requirement, outcomes: list[str]) -> str:
    """Met only when there is a test and every one of them passed."""
    if row.id.startswith("DOC-"):
        document = row.proof.strip("`")
        written = (REPO / document).exists()
        return f"by document {document}" + ("" if written else " (not written yet)")
    if row.bonus and not outcomes:
        return "bonus, not built"
    return _status(outcomes)


def _status(outcomes: list[str]) -> str:
    if not outcomes:
        return "NO TEST"
    if "failed" in outcomes:
        return "FAILING"
    if {"skipped", "not run"} & set(outcomes):
        return "NOT CHECKED"
    return "KNOWN LIMIT" if "xfail" in outcomes else "met"


class RequirementReport:
    """Notes how each test ended, then prints one line per requirement."""

    def __init__(self, root: Path):
        self.root = root
        self.ended: dict[str, str] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        # One test reports three times: set-up, the test itself, and clean-up.
        before = self.ended.get(report.nodeid)
        if report.failed or before == "failed":
            self.ended[report.nodeid] = "failed"
        elif hasattr(report, "wasxfail"):
            self.ended[report.nodeid] = "xfail"
        elif report.skipped:
            self.ended[report.nodeid] = "skipped"
        elif report.when == "call":
            self.ended[report.nodeid] = "passed"

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        # The tests are listed afresh, so one left out of this run counts as not checked.
        outcomes = defaultdict(list)
        for test in tagged_tests(self.root / TESTS, self.root):
            ended = self.ended.get(test.nodeid, "not run")
            if ended == "xfail" and not test.marked:
                # A test that gives up by itself (pytest.xfail()), with no mark, was not checked.
                ended = "skipped"
            elif ended == "passed" and test.marked:
                # `--runxfail` switches the marks off. A known limit that passes then is as much a
                # break as when strict xfail stops it, so never "met".
                ended = "failed"
            for requirement in test.requirement_ids:
                outcomes[requirement].append(ended)

        rows = read_requirements(self.root / LIST)
        statuses = {row.id: status_of(row, outcomes[row.id]) for row in rows}
        width = max(map(len, statuses.values()))
        terminalreporter.section(f"requirements, from {LIST}")
        for row in rows:
            terminalreporter.line(f"{row.id:<8} {statuses[row.id]:<{width}}  {row.requirement}")
        met = sum(status == "met" for status in statuses.values())
        terminalreporter.line(f"\n{met} of {len(rows)} met by tests.")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--requirements", action="store_true", help=f"then print the status of each line of {LIST}"
    )
    parser.addoption(
        "--fast",
        action="store_true",
        help="treat the detector models as absent: the tests that load them skip, with a reason",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "req(*ids): the requirements this test proves")
    if config.getoption("fast"):
        # Read by tests/ocr_models.py, and passed on to any pytest a test starts.
        os.environ[FAST] = "1"
    if config.getoption("requirements"):
        config.pluginmanager.register(RequirementReport(config.rootpath))
