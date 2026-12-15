"""Ties each requirement test to its line in docs/requirements.md, and reports what is done.

    @req("BILL-1")        this test proves requirement BILL-1
    @pending("Task 9")    not built yet: the test must fail, and Task 9 removes this mark

`uv run pytest --requirements` runs the tests, then prints every requirement and its status.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).parents[1]
LIST = "docs/requirements.md"
TESTS = "tests/acceptance"


def req(*requirement_ids: str) -> pytest.MarkDecorator:
    return pytest.mark.req(*requirement_ids)


def pending(task: str) -> pytest.MarkDecorator:
    """Strict: if the test passes with this mark still on, the suite breaks."""
    return pytest.mark.xfail(strict=True, reason=task)


# ---- Reading the list and the tests ----


@dataclass(frozen=True)
class Requirement:
    id: str
    requirement: str
    proof: str  # what the test checks, or the document that proves it
    task: str  # the last task it needs, or "Bonus"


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
    task: int | None  # the task it is pending for
    marked: bool = False  # carries an xfail mark, even one whose reason isn't "Task N"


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
    marks = list(item.iter_markers("xfail"))
    # A mark whose reason isn't "Task N" has no task, so the report can't call the test met.
    reasons = [re.fullmatch(r"Task (\d+)", str(mark.kwargs.get("reason", ""))) for mark in marks]
    tasks = [int(found[1]) for found in reasons if found]
    return TaggedTest(item.nodeid, tuple(ids), max(tasks, default=None), bool(marks))


# ---- The report ----


def status_of(row: Requirement, outcomes: list[str]) -> str:
    """Met only when there is a test and every one of them passed."""
    if row.id.startswith("DOC-"):
        document = row.proof.strip("`")
        written = (REPO / document).exists()
        return f"by document {document}" + ("" if written else " (not written yet)")
    if not row.task.isdigit():
        return f"{row.task.lower()}, not started" if not outcomes else _status(outcomes)
    return _status(outcomes)


def _status(outcomes: list[str]) -> str:
    if not outcomes:
        return "NO TEST"
    if "failed" in outcomes:
        return "FAILING"
    if {"skipped", "not run"} & set(outcomes):
        return "NOT CHECKED"
    tasks = [int(o.removeprefix("pending Task ")) for o in outcomes if o.startswith("pending")]
    return f"pending Task {max(tasks)}" if tasks else "met"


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
            # Covers pytest.xfail() called inside a test as well as the @pending mark.
            self.ended[report.nodeid] = "pending"
        elif report.skipped:
            self.ended[report.nodeid] = "skipped"
        elif report.when == "call":
            self.ended[report.nodeid] = "passed"

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        # The tests are listed afresh, so one left out of this run counts as not checked.
        outcomes = defaultdict(list)
        for test in tagged_tests(self.root / TESTS, self.root):
            ended = self.ended.get(test.nodeid, "not run")
            if ended == "pending":
                # A test that gives up by itself, with no @pending mark, has not been checked.
                ended = f"pending Task {test.task}" if test.task else "skipped"
            elif ended == "passed" and test.marked:
                # `--runxfail` switches the marks off. A test still marked pending that passes is
                # as much a break as when the suite stops it (strict xfail), so never "met".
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


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "req(*ids): the requirements this test proves")
    if config.getoption("requirements"):
        config.pluginmanager.register(RequirementReport(config.rootpath))
