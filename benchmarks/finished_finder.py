"""How much of the benchmark's texts the finished finder hides.

Run after `benchmarks.pii_detectors`, which saves what each model found: this reads those spans
(`benchmarks/.cache/`) and runs everything else the service has on top of them: the ID shapes, the
context layer and the safety net, settled by the finder's own overlap rule. So it is the finder as
built, without loading a 4 GB model for each of 160 texts.

    uv run --group benchmarks python -m benchmarks.finished_finder

It is not a benchmark: no candidate is chosen by it, and the context layer was written while
looking at these same fake documents, so its figures are the best case and not a promise. It is
here so that a figure quoted in the guide can be repeated. Printed, and not saved.
"""

import json

from benchmarks.pii_corpus import Score, build_documents
from benchmarks.pii_detectors import CACHE
from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import PiiFinder

MODELS = ["gliner", "chitragupta"]  # the detectors named in config/tools.yaml


class Cached:
    """A model's findings for one text, from the benchmark's cache. The kind is not scored."""

    rank = Rank.NAME

    def __init__(self, name: str, spans: list):
        self.name, self.spans = name, spans

    def find(self, text: str, language: str) -> list[Finding]:
        return [Finding(Kind.PERSON, a, b, Source.local_model, 0.9) for a, b in self.spans]


def main() -> None:
    documents = build_documents()
    spans = {name: json.loads((CACHE / f"pii_{name}.json").read_text("utf-8")) for name in MODELS}
    everything, without_table = Score(), Score()
    by_kind: dict[str, list[int]] = {}
    for n, doc in enumerate(documents):
        models = [Cached(name, spans[name]["spans"][n]) for name in MODELS]
        finder = PiiFinder([IdShapes(), ContextDetector(), *models])
        hidden = bytearray(len(doc.text))
        for found in finder.find(doc.text):
            hidden[found.start : found.end] = b"\1" * (found.end - found.start)
        everything.add(doc, hidden)
        if not doc.template.startswith("table"):
            without_table.add(doc, hidden)
        for place in doc.found:
            if place.kind in {
                "PERSON",
                "ADDRESS",
                "AADHAAR",
                "PAN",
                "GSTIN",
                "IFSC",
                "PHONE",
                "EMAIL",
                "PINCODE",
                "CONSUMER_NO",
                "METER_NO",
            }:
                tally = by_kind.setdefault(place.kind, [0, 0])
                tally[1] += 1
                tally[0] += not all(all(hidden[a:b]) for a, b in place.counted)
    for label, score in (("all texts", everything), ("without the spreadsheet", without_table)):
        missed, total = score.missed()
        over = 100 * score.others[0] / score.others[1]
        print(
            f"{label}: {missed} of {total} missed ({100 * missed / total:.1f}%), "
            f"{over:.1f}% of other words hidden (no `allowed` list, so dates and amounts too)"
        )
    for kind, (missed, total) in sorted(by_kind.items()):
        if missed:
            print(f"  {kind}: {missed} of {total} missed")


if __name__ == "__main__":
    main()
