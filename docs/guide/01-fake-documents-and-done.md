# Page 1: Fake documents, and what "done" means

This page covers the first milestone. Right now it only covers how "done" is defined and how fixes are proved. Later tasks add the fake documents to this page.

## How "done" is defined

"Done" must not mean "the code looks finished". It means: every line in `docs/requirements.md` has a test or a document behind it, and those tests pass.

Two rules keep this honest:

- Tests are written first. A test is a small program that checks one thing about the code. We use a tool called pytest to run them. We run a new test and watch it fail for the reason we expect. Only then do we write the code. A test that has never failed proves nothing, because it might pass no matter what the code does.
- A requirement test for something not built yet is marked `@pending`. It is expected to fail. If it starts passing while the mark is still on, the suite breaks. That forces whoever built the feature to remove the mark, so the list of what is finished is always true.

## How a fix is proved

Suppose a test fails, we change something, and the test goes green. It feels like we fixed it. But a green test does not tell us which change did the work. Another change, made earlier or later, may be what really fixes it. The change we are proud of may do nothing.

So every fix goes through `scripts/prove_fix.py`. It is run with `uv`, the tool that manages this project's Python and its packages. It also uses `git`, the tool that records every change to the project as a numbered step called a commit. In plain words, the script does this:

1. It makes a separate copy of the repo. Git calls this a worktree. Your own working folder is never touched.
2. In the copy, it runs the test and checks it passes. If it does not pass, there is nothing to prove, and the script says it can't tell.
3. It undoes only the one commit that is meant to be the fix. Git calls this a revert.
4. It puts the `tests/` and `samples/` folders back as they were, because a fix commit usually carries its own test, and undoing the commit would delete the test.
5. It runs the test again. If the test now fails, that commit was the fix. If it still passes, that commit was not the fix.
6. It deletes the copy.

There are three answers, and they are told apart by the exit code (a number a program hands back when it finishes):

| Exit code | Meaning | When |
|---|---|---|
| 0 | Proved | The test fails once the commit is undone. |
| 1 | Not proved | The test still passes without this change. |
| 2 | Can't tell | The test already fails before the undo, or the undo conflicts with later commits, or the tests could not run at all. |

"Can't tell" is not a pass. Pytest has its own exit codes. Code 1 means "the tests ran and at least one failed". Any other code, such as a test file that cannot even be loaded because a module it imports at the top is missing, means the tests did not run properly. The script only treats code 1 as proof.

### Two limits to know about

- **The copy holds only committed files.** It is made from the last commit. Anything git ignores is missing from it, such as `models/`, `data/` and `.env`, and so is any change you have not committed. A test that needs one of those fails in the copy before anything is undone, and the answer is "can't tell". The fix itself must be committed before you run the checker.
- **The checker sees that the test failed, not why.** If the test fails for a different reason after the undo, the checker still says "proved". For example, a test that imports a module inside its own function can fail with an import error once the undo removes that module. Pytest counts that as an ordinary failure, so it looks like proof. When in doubt, read the failure message. To do that, run the same tests by hand on a copy with the commit undone.

### Worked example: two changes, only one is the real fix

A toy project has a function `value()` that should return 2. A bug makes it return 1. Its test says `assert value() == 2`, so the test fails.

Then two commits are made:

- Commit X is a bystander. It adds a harmless note in another file. It has nothing to do with `value()`.
- Commit F is the real fix. It turns on a switch that makes `value()` return 2.

After both, the test is green. Looking at the green test alone, X and F look equally likely to be the fix. Run the checker on each:

- On X: it undoes X in the copy. F is still there, so the test still passes. Result: **not proved**, exit code 1, with the message "the test run still passes without this change". X is not what makes the test pass.
- On F: it undoes F in the copy. The switch is off again, so the test fails. Result: **proved**, exit code 0. F is the fix.

This is built as a test in `tests/test_prove_fix.py`: `test_change_that_did_not_fix_it_is_caught`. The real fix being proved is `test_real_fix_is_proved`.

### Second example: two changes that each hide the bug

Sometimes there is no single fix. Suppose the toy `value()` returns 2 if switch A or switch B is on. Commit A turns on switch A. Commit B turns on switch B. After both, the test is green, and both authors believe they fixed the bug.

Run the checker on A. It undoes A, but B is still on, so the test still passes: **not proved**. Run it on B. A is still on, so again **not proved**. Each commit hides the other. The test is green, but neither change can be shown to matter.

That is the warning sign. The next step is to ask what the test really checks. It may need to check each switch on its own. Once the test fails when either switch alone is off, each fix can be proved separately.

This is built as a test in `tests/test_prove_fix.py`: `test_two_changes_that_each_hide_the_bug`.

## Files to open first

- `scripts/prove_fix.py`: the checker. The function `prove_fix` does the six steps above.
- `tests/test_prove_fix.py`: builds a tiny git repo for each test, so you can see every case.

## How to try it

```
uv run python scripts/prove_fix.py --change <commit> --tests <test ids>
```

A test id looks like `tests/test_x.py::test_name`. The command prints one plain sentence saying what happened. Run `uv run pytest tests/test_prove_fix.py -v` to see the checker's own tests.

## What the panel might ask

- **Why not just trust a green test?** Because a green test does not say which change fixed it. The checker shows that one specific change is what matters.
- **Why does "can't tell" exist?** A broken test setup looks like a failing test. If we counted it as proof, we could "prove" a fix that does nothing.
- **Does it change my files?** No. It works in a temporary copy and removes it, even when something goes wrong. The tests check that an unsaved file in the working folder is left alone.
- **Does it need my git settings?** No. The checker's own tests build their repos with a local name and email, and signing turned off, so they do not read or change the machine's git config.
