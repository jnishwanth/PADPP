"""Score the bills of unfamiliar layouts in samples/layouts/ and the held-out bill.

    uv run python -m evaluation.layouts               rules only
    uv run python -m evaluation.layouts --with-llm    rules only, then with the local LLM

Run with the detector models, in a data folder of its own. Bills 01 to 05 are dev: each wrong
field is named, so a fix can be found. Bills 06 to 10 are test and the held-out bill is held out:
only their totals are printed, so nobody tunes on them (samples/layouts/README.md).

`--with-llm` runs the same bills a second time with the model in PADPP_LOCAL_LLM_URL and
PADPP_LOCAL_LLM_MODEL (.env or the shell), which is asked for the fields the rules missed.
Both zones are pointed at that one local model, as in evaluation/run.py, so nothing is sent to
an outside service. It stops before reading a bill if no local model is set, because the mock
would answer nothing and the two runs would look the same.
"""

import argparse
import sys
import tempfile
from pathlib import Path

from evaluation.run import HELDOUT, REPO, _environment, _process, _service, _truth_from

LAYOUTS = REPO / "samples" / "layouts"
DEV = {"01", "02", "03", "04", "05"}
GROUPS = ("dev", "test", "held-out")
MODELS_MISSING = (
    "  (the detector models are missing: personal data is found less well, and no LLM is "
    "called; run `uv run padpp` once to fetch them)"
)


def _bills() -> list[tuple[Path, Path]]:
    bills = [
        (pdf, pdf.with_name(pdf.stem + ".truth.json")) for pdf in sorted(LAYOUTS.glob("*.pdf"))
    ]
    return [*bills, (HELDOUT / "bill.pdf", HELDOUT / "bill.truth.json")]


def _group(pdf: Path) -> str:
    if pdf.parent != LAYOUTS:
        return "held-out"
    return "dev" if pdf.name[:2] in DEV else "test"


def run(with_llm: bool) -> list[str]:
    """One pass over the bills: a total for each group, and the lines under it."""
    totals = {group: [0, 0] for group in GROUPS}
    lines = {group: [] for group in GROUPS}
    used = {group: 0 for group in GROUPS}
    other = {group: 0 for group in GROUPS}
    worst_leak, unreachable = 0.0, 0
    with tempfile.TemporaryDirectory() as folder:
        env = _environment(Path(folder), with_llm=with_llm)
        services, prompts = _service(env)
        out = []
        if not services.finder.ready:
            out.append(MODELS_MISSING)
        for pdf, truth in _bills():
            row = _process(
                services, prompts, pdf.read_bytes(), pdf.name, _truth_from(truth), pdf.stem, None
            )
            group = _group(pdf)
            right, total = sum(row.fields.values()), len(row.fields)
            totals[group][0] += right
            totals[group][1] += total
            used[group] += row.llm_used
            # A bill the local model said was something else is read as GENERIC: worth seeing.
            other[group] += row.document_type != "EB_BILL"
            worst_leak = max(worst_leak, row.leak_in_prompts)
            line = f"  {pdf.stem}: {right}/{total} {row.document_type} {row.status}"
            if with_llm:
                # A model that could not be reached counts as asked; say so, or a dead server
                # would read as a model that answered nothing.
                down = "llm_unavailable" in row.warnings
                unreachable += down
                line += f" llm={'unreachable' if down else 'yes' if row.llm_used else 'no'}"
            if group == "dev":
                line += "  wrong: " + ", ".join(f for f, ok in row.fields.items() if not ok)
            lines[group].append(line)
    for group in GROUPS:
        right, total = totals[group]
        head = f"{group}: {right}/{total}"
        if other[group]:
            head += f"  ({other[group]} not read as a bill)"
        if with_llm:
            head += f"  (LLM asked for {used[group]} of {len(lines[group])} bills)"
        out += [head, *lines[group]]
    if with_llm:
        # The share of a bill's personal values readable in what was sent: 0 is the only pass.
        out.append(f"worst share of personal values in a prompt: {worst_leak:.1%}")
        if unreachable:
            out.append(f"the model could not be reached for {unreachable} bills: not a fair run")
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--with-llm",
        action="store_true",
        help="also run with the model in PADPP_LOCAL_LLM_URL and PADPP_LOCAL_LLM_MODEL",
    )
    args = parser.parse_args(argv)
    if args.with_llm:
        env = _environment(Path(tempfile.gettempdir()), with_llm=True)  # read only
        if not (env.get("PADPP_LOCAL_LLM_URL") and env.get("PADPP_LOCAL_LLM_MODEL")):
            sys.exit("--with-llm needs PADPP_LOCAL_LLM_URL and PADPP_LOCAL_LLM_MODEL")
    print("Rules only")
    print("\n".join(run(with_llm=False)))
    if args.with_llm:
        print(f"\nWith the local LLM ({env['PADPP_LOCAL_LLM_MODEL']})")
        print("\n".join(run(with_llm=True)))


if __name__ == "__main__":
    main()
