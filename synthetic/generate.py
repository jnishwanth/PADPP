"""Make fake documents and their correct answers.

`uv run python -m synthetic.generate` rebuilds everything in samples/.
"""

import json
import random
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path

from synthetic import bill_bescom, bill_tangedco, deeds, notices, scans, tables
from synthetic.common import Truth

_DRAW = {
    "bill_bescom": bill_bescom.bescom,
    "bill_tangedco": bill_tangedco.tangedco,
    "bill_tangedco_scan": bill_tangedco.tangedco,
    "deed_simple": deeds.simple,
    "deed_multi_scan": deeds.multi,
    "deed_injection": deeds.with_injection,
    "table_customers": tables.customers,
    "notice_circular": notices.circular,
}
TEMPLATES = list(_DRAW)
SAMPLES = Path(__file__).parents[1] / "samples"


@dataclass
class Sample:
    name: str  # the file's name
    data: bytes
    truth: Truth


def draw(template: str, seed: int) -> tuple[bytes, Truth]:
    """The document before any scanning, so its text can still be read."""
    return _DRAW[template](random.Random(f"{template} {seed}"))


def make(template: str, seed: int) -> Sample:
    """One finished document. The same template and seed always give the same one."""
    data, truth = draw(template, seed)
    if template.endswith("_scan"):
        # The name is part of the seed, or page 1 of every scan would be damaged the same way.
        data = scans.scan(data, "scan", zlib.crc32(f"{template} {seed}".encode()))
    ending = "xlsx" if template.startswith("table") else "pdf"
    return Sample(f"{template}.{ending}", data, truth)


def write_samples(folder: Path) -> None:
    folder.mkdir(exist_ok=True)
    for template in TEMPLATES:
        sample = make(template, 1)
        (folder / sample.name).write_bytes(sample.data)
        # str() writes dates as 2026-10-14 and amounts as "1905.60".
        answers = json.dumps(asdict(sample.truth), default=str, ensure_ascii=False, indent=2)
        (folder / f"{template}.truth.json").write_text(answers + "\n", "utf-8")


if __name__ == "__main__":
    write_samples(SAMPLES)
    print(f"Wrote {len(TEMPLATES)} documents and their answers to {SAMPLES}")
