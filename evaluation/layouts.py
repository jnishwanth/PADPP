"""Score the bills of unfamiliar layouts in samples/layouts/ and the held-out bill.

    uv run python -m evaluation.layouts

Rules only, with the detector models, in a data folder of its own. Bills 01 to 05 are dev: each
wrong field is named, so a fix can be found. Bills 06 to 10 are test and the held-out bill is
held out: only their totals are printed, so nobody tunes on them (samples/layouts/README.md).
"""

import tempfile
from pathlib import Path

from evaluation.run import HELDOUT, REPO, _environment, _process, _service, _truth_from

LAYOUTS = REPO / "samples" / "layouts"
DEV = {"01", "02", "03", "04", "05"}


def main() -> None:
    bills = [
        (pdf, pdf.with_name(pdf.stem + ".truth.json")) for pdf in sorted(LAYOUTS.glob("*.pdf"))
    ]
    bills.append((HELDOUT / "bill.pdf", HELDOUT / "bill.truth.json"))
    groups = ("dev", "test", "held-out")
    totals = {group: [0, 0] for group in groups}
    lines = {group: [] for group in groups}
    with tempfile.TemporaryDirectory() as folder:
        services, prompts = _service(_environment(Path(folder), with_llm=False))
        for pdf, truth in bills:
            row = _process(
                services, prompts, pdf.read_bytes(), pdf.name, _truth_from(truth), pdf.stem, None
            )
            if pdf.parent != LAYOUTS:
                group = "held-out"
            else:
                group = "dev" if pdf.name[:2] in DEV else "test"
            right, total = sum(row.fields.values()), len(row.fields)
            totals[group][0] += right
            totals[group][1] += total
            line = f"  {pdf.stem}: {right}/{total} {row.document_type} {row.status}"
            if group == "dev":
                line += "  wrong: " + ", ".join(f for f, ok in row.fields.items() if not ok)
            lines[group].append(line)
    for group in groups:
        right, total = totals[group]
        print(f"{group}: {right}/{total}")
        print("\n".join(lines[group]))


if __name__ == "__main__":
    main()
