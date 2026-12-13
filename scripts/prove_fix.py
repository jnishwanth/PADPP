"""Show that one commit is what makes a test pass.

A test turning green does not say which change fixed it: another commit may be doing
the work. So this makes a separate copy of the repo (a git worktree), undoes only the
given commit there, and runs the tests again. If they fail, that commit was the fix.

    uv run python scripts/prove_fix.py --change <commit> --tests <test ids...>

Exit code 0 = proved, 1 = not proved, 2 = can't tell.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

PROVED, NOT_PROVED, CANT_TELL = 0, 1, 2

# Pytest's own exit codes. Only these two mean "the tests ran and gave an answer".
PYTEST_PASSED, PYTEST_FAILED = 0, 1

# Put back to HEAD after the undo. A fix commit usually carries its own test, so
# undoing it would delete the very test we need to run.
KEEP_AT_HEAD = ("tests", "samples")


@dataclass
class Outcome:
    code: int
    text: str


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def _run_tests(folder: Path, tests: list[str]) -> int:
    # The copy's own src must win over any installed copy of the project.
    src = str(folder / "src")
    old = os.environ.get("PYTHONPATH")
    env = {
        **os.environ,
        "PYTHONPATH": src + os.pathsep + old if old else src,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, check=False).returncode


def _put_back_at_head(folder: Path) -> None:
    for name in KEEP_AT_HEAD:
        if _git(folder, "cat-file", "-e", f"HEAD:{name}").returncode != 0:
            continue
        # Remove first, so a file the undo brought back is not left behind.
        _git(folder, "rm", "-r", "-f", "-q", "--ignore-unmatch", "--", name)
        _git(folder, "checkout", "HEAD", "--", name)


def prove_fix(repo: Path, change: str, tests: list[str]) -> Outcome:
    found = _git(repo, "rev-parse", "--verify", "--quiet", f"{change}^{{commit}}")
    if found.returncode != 0:
        return Outcome(CANT_TELL, f"Can't tell: there is no commit called '{change}'.")
    short = found.stdout.strip()[:8]

    scratch = Path(tempfile.mkdtemp(prefix="prove_fix_"))
    copy = scratch / "copy"
    try:
        added = _git(repo, "worktree", "add", "--detach", str(copy), "HEAD")
        if added.returncode != 0:
            return Outcome(CANT_TELL, "Can't tell: could not make a separate copy of the repo.")

        if _run_tests(copy, tests) != PYTEST_PASSED:
            return Outcome(
                CANT_TELL,
                "Can't tell: the tests fail before undoing anything, "
                "so there is no fix to prove yet.",
            )

        undone = _git(copy, "revert", "--no-commit", found.stdout.strip())
        if undone.returncode != 0:
            return Outcome(
                CANT_TELL,
                f"Can't tell: commit {short} could not be undone cleanly, "
                "probably because later commits changed the same lines.",
            )
        _put_back_at_head(copy)

        code = _run_tests(copy, tests)
        if code == PYTEST_FAILED:
            return Outcome(
                PROVED,
                f"Proved: with commit {short} undone the tests fail again, "
                "so this commit is what makes them pass.",
            )
        if code == PYTEST_PASSED:
            return Outcome(
                NOT_PROVED,
                f"Not proved: the test run still passes without this change (commit {short}). "
                "Something else is making it pass. Find what, or improve the test.",
            )
        return Outcome(
            CANT_TELL,
            f"Can't tell: with commit {short} undone the tests could not run properly "
            f"(pytest exit code {code}), which is not the same as failing.",
        )
    finally:
        _git(repo, "worktree", "remove", "--force", str(copy))
        _git(repo, "worktree", "prune")
        shutil.rmtree(scratch, ignore_errors=True)  # in case worktree remove failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prove that one commit is what fixes a test.")
    parser.add_argument("--change", required=True, help="the commit that is meant to be the fix")
    parser.add_argument("--tests", required=True, nargs="+", help="pytest test ids to run")
    args = parser.parse_args(argv)

    top = _git(Path.cwd(), "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        print("Can't tell: this is not inside a git repo.")
        return CANT_TELL
    outcome = prove_fix(Path(top.stdout.strip()), args.change, args.tests)
    print(outcome.text)
    return outcome.code


if __name__ == "__main__":
    sys.exit(main())
