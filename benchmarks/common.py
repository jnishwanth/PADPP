"""What every benchmark shares: where the results go and how they are written."""

import json
import platform
from datetime import date
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def machine() -> str:
    return f"{platform.platform()}, {platform.machine()}, Python {platform.python_version()}"


def save_table(name: str, rule: str, rows: list[dict], note: str = "") -> None:
    """Write benchmarks/results/<name>.md and <name>.json.

    The rule for picking a winner is saved with the numbers, so that nobody can say it was
    chosen after the result was known. `note` is for the outcome, such as the winner.
    """
    RESULTS.mkdir(exist_ok=True)
    today, where = date.today().isoformat(), machine()
    record = {"name": name, "date": today, "machine": where, "rule": rule, "rows": rows}
    if note:
        record["note"] = note
    (RESULTS / f"{name}.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False, default=str) + "\n", "utf-8"
    )

    heads = list(rows[0]) if rows else []
    lines = [
        f"# {name}",
        "",
        f"Run on {today}. Machine: {where}.",
        "",
        "**Rule, written before the run**",
        "",
        rule,
        "",
    ]
    lines += ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
    lines += ["| " + " | ".join(str(row[h]) for h in heads) + " |" for row in rows]
    if note:
        lines += ["", note]
    (RESULTS / f"{name}.md").write_text("\n".join(lines) + "\n", "utf-8")
