# Build log

One short entry per task: what was added, tests added, decisions made, fixes proved, and anything left open.

## Task 1: Project setup and the fix checker

**Added**
- The uv project: `pyproject.toml` (Python 3.13 only, `src/` layout, `dev` group with pytest and ruff, an empty `benchmarks` group), `.python-version`, `.gitignore`, `uv.lock`, and an empty `src/padpp/` package.
- `scripts/prove_fix.py`: undoes one commit in a separate git worktree and expects the test to fail again. Exit code 0 means proved, 1 not proved, 2 can't tell.
- The first guide pages: `docs/guide/README.md` and `docs/guide/01-fake-documents-and-done.md`.

**Tests added**: `tests/test_prove_fix.py`, 10 tests. They cover a real fix, a bystander commit, two changes that each hide the bug, a test that fails before the undo, a conflicting undo, an unknown commit, tests that cannot run after the undo, the working folder being left alone, the temporary copy being removed, `tests/` being put back after the undo, and a run of the real script from the command line.

**Decisions**
- Pytest runs with strict markers and with warnings treated as errors.
- Only exit codes 0 and 1 from pytest count as an answer after the undo. Anything else (such as an import error) is "can't tell", not proof.
- The checker's test repos set their own git name and email, turn off commit signing, and ignore the machine's git config.
- The project is built with `uv_build`, uv's own build tool. It understands the `src/` layout with no extra settings, and it is the one uv recommends, so there is nothing else to install.
- `pythonpath = ["scripts"]` in the pytest settings. `scripts/` is a plain folder, not a package, so without this the tests could not do `import prove_fix`.
- Ruff (the linter and formatter) skips the `docs` folder and `.superpowers`. Ruff also reformats the Python examples written inside markdown files, and on the first run it silently rewrote the plan. Documents are not code, so they are left alone.
- `[project.scripts]` is left out until the task that creates the command-line tool.

**Fixes proved**: none yet. This task builds the checker itself.

**Open**: nothing.
