"""Tests for scripts/prove_fix.py. Each one builds a tiny git repo in a temp folder.

The toy project is one function, value(), that must return 2. It returns 1 unless
switch A or switch B is on. So the bug can be hidden by either of two separate changes,
which is the situation prove_fix exists to catch.
"""

import os
import subprocess
import sys
from pathlib import Path

import prove_fix
import pytest

SCRIPT = Path(prove_fix.__file__)
TEST_ID = "tests/test_lib.py::test_value"

# The switches sit far apart so undoing one change never conflicts with the other.
LIB = """A = {a}
{gap}
B = {b}


def value():
    return 2 if (A or B) else 1
"""
GAP = "# padding\n" * 5
TEST_LIB = "from lib import value\n\n\ndef test_value():\n    assert value() == 2\n"


class Repo:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir()
        self.git("init", "-q", "-b", "main")
        # Local identity, so the tests never touch or depend on the machine's git config.
        self.git("config", "user.name", "Test Author")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=self.path, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    def write(self, name: str, text: str) -> None:
        file = self.path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def read(self, name: str) -> str:
        return (self.path / name).read_text()

    def status(self) -> str:
        return self.git("status", "--porcelain")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def set_lib(self, a: str, b: str) -> None:
        self.write("src/lib.py", LIB.format(a=a, b=b, gap=GAP.rstrip("\n")))

    def commit_bug(self) -> str:
        self.set_lib("False", "False")
        self.write("tests/test_lib.py", TEST_LIB)
        return self.commit("add value() and its test; the test fails")

    def commit_bug_without_test(self) -> str:
        self.set_lib("False", "False")
        return self.commit("add value(); no test yet")

    def commit_fix_with_its_test(self) -> str:
        self.set_lib("True", "False")
        self.write("tests/test_lib.py", TEST_LIB)
        return self.commit("fix: switch A on, with the test that shows it")

    def commit_fix(self) -> str:
        self.set_lib("True", "False")
        return self.commit("fix: switch A on")

    def commit_second_fix(self) -> str:
        self.set_lib("True", "True")
        return self.commit("fix: switch B on")

    def commit_unrelated_change(self) -> str:
        self.write("src/other.py", "UNRELATED = 1\n")
        return self.commit("add something that has nothing to do with value()")

    def commit_later_overwritten(self) -> str:
        # A is rewritten on the very next commit, so undoing this one cannot be done cleanly.
        self.set_lib("True", "False")
        first = self.commit("fix: switch A on")
        self.set_lib("1", "False")
        self.commit("change A again")
        return first

    def commit_module_with_its_test(self) -> str:
        self.write("src/extra.py", "def extra():\n    return 1\n")
        self.write(
            "tests/test_extra.py",
            "from extra import extra\n\n\ndef test_extra():\n    assert extra() == 1\n",
        )
        return self.commit("add extra() and its test")

    def ready_fix(self) -> str:
        self.commit_bug()
        return self.commit_fix()


@pytest.fixture(autouse=True)
def no_machine_git_config(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "toy")


def prove(repo, change, tests=(TEST_ID,)):
    return prove_fix.prove_fix(repo.path, change, list(tests))


def test_real_fix_is_proved(repo):
    repo.commit_bug()
    fix = repo.commit_fix()
    result = prove(repo, fix)
    assert result.code == 0
    assert "Proved" in result.text


def test_change_that_did_not_fix_it_is_caught(repo):  # another commit is doing the work
    repo.commit_bug()
    bystander = repo.commit_unrelated_change()
    repo.commit_fix()
    result = prove(repo, bystander)
    assert result.code == 1 and "still passes without this change" in result.text


def test_two_changes_that_each_hide_the_bug(repo):
    repo.commit_bug()
    a = repo.commit_fix()
    b = repo.commit_second_fix()
    assert prove(repo, a).code == 1 and prove(repo, b).code == 1


def test_failing_test_or_conflict_means_cannot_tell(repo):
    bug = repo.commit_bug()
    before = prove(repo, bug)
    assert before.code == 2 and "fail before undoing" in before.text
    conflict = prove(repo, repo.commit_later_overwritten())
    assert conflict.code == 2 and "could not be undone" in conflict.text


def test_unknown_commit_means_cannot_tell(repo):
    repo.ready_fix()
    assert prove(repo, "no-such-commit").code == 2


def test_tests_that_cannot_run_after_the_undo_mean_cannot_tell(repo):
    # Undoing the change removes extra.py, so the test breaks on import. That is not a
    # test that "fails again", and must not be mistaken for proof.
    repo.commit_bug()
    repo.commit_fix()
    change = repo.commit_module_with_its_test()
    result = prove(repo, change, ["tests/test_extra.py::test_extra"])
    assert result.code == 2


def test_working_folder_is_untouched(repo):
    fix = repo.ready_fix()
    repo.write("notes.txt", "unsaved")
    prove(repo, fix)
    assert repo.read("notes.txt") == "unsaved" and repo.status() == "?? notes.txt"


def test_temporary_copy_is_removed_even_when_it_cannot_tell(repo):
    bug = repo.commit_bug()
    prove(repo, bug)
    prove(repo, repo.commit_fix())
    assert repo.git("worktree", "list").count("\n") == 0


def test_tests_folder_is_put_back_after_the_undo(repo):
    # The fix and its test share a commit, so undoing it deletes the test as well.
    # Without putting tests/ back there would be nothing to run, and no proof.
    repo.commit_bug_without_test()
    fix = repo.commit_fix_with_its_test()
    assert prove(repo, fix).code == 0


def test_script_runs_from_the_command_line(repo):
    repo.commit_bug()
    fix = repo.commit_fix()
    run = subprocess.run(
        [sys.executable, str(SCRIPT), "--change", fix, "--tests", TEST_ID],
        cwd=repo.path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0 and "Proved" in run.stdout
