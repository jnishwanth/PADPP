# Page 1: Fake documents, and what "done" means

This page covers the first milestone. Right now it only covers how "done" is defined and how fixes are proved. Later tasks add the fake documents to this page.

## How "done" is defined

"Done" must not mean "the code looks finished". It means: every line in `docs/requirements.md` has a test or a document behind it, and those tests pass.

Two rules keep this honest:

- Tests are written first. We run a new test and watch it fail for the reason we expect. Only then do we write the code. A test that has never failed proves nothing, because it might pass no matter what the code does.
- A requirement test for something not built yet is marked `@pending`. It is expected to fail. If it starts passing while the mark is still on, the suite breaks. That forces whoever built the feature to remove the mark, so the list of what is finished is always true.

## How a fix is proved

Suppose a test fails, we change something, and the test goes green. It feels like we fixed it. But a green test does not tell us which change did the work. Another change, made earlier or later, may be what really fixes it. The change we are proud of may do nothing.

So every fix goes through `scripts/prove_fix.py`. In plain words, it does this:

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

"Can't tell" is not a pass. A test that crashes on a missing import is not the same as a test that fails, so the script refuses to treat it as proof.

### Worked example: two changes, only one is the real fix

A toy project has a function `value()` that should return 2. It returns 1 because of a bug. Its test says `assert value() == 2`, so the test fails.

Two people each make a change that makes `value()` return 2:

- Commit A turns on switch A.
- Commit B turns on switch B.

The function returns 2 if either switch is on. After both commits the test is green. Both people believe they fixed the bug.

Now run the checker on commit A. It undoes A in the copy. Switch B is still on, so the test still passes. Result: **not proved**, exit code 1, with the message "the test run still passes without this change". A is not what makes the test pass.

Run it on commit B. The same thing happens: A is still on. Also **not proved**.

Both commits hide the bug from each other. The test is green, but neither change can be shown to matter. That is the warning sign. The next step is to ask what the test really checks. For example, the test might need to check each switch alone. Once the test is improved so that it fails when either switch is off, each fix can be proved on its own.

If only A had existed, undoing it would turn the test red, and the checker would say **proved**.

This exact situation is built as a test in `tests/test_prove_fix.py` (`test_two_changes_that_each_hide_the_bug`).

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
